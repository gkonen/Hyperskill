
import socket
import logging
import time
import threading
from queue import Queue, Empty
from enum import Enum
from dataclasses import dataclass, field
from typing import Callable, Self, Optional, Any

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s  %(levelname)-5.5s - %(message)s",
    filename="app.log",
    filemode="w",
    encoding="utf-8"
)

HOST = "127.0.0.1"
PORT = 6379
CRLF = b"\r\n"

#region EXCEPTIONS DECLARATION
class FormatException(Exception):
    ...
class FormatArrayException(FormatException):
    ...
class FormatBulkException(FormatException):
    ...
class CommandNotFoundException(Exception):
    ...

class RequestException(Exception):
    ...
class BadRequestException(RequestException):
    ...
#endregion

#region ENUM DECLARATION
class MESSAGETAG(Enum):
    STRING = b'+'
    ARRAY = b'*'
    ERROR = b'-'
    NULL = b'$-1'

class COMMANDTYPE(Enum):
    PING = 'PING'
    ECHO = 'ECHO'
    SET = 'SET'
    DEL = 'DEL'
    GET = 'GET'
    SUB = 'SUBSCRIBE'
    PUB = 'PUBLISH'
    UNSUB = 'UNSUBSCRIBE'
    ERROR = 'ERROR'
    EXIT = 'EXIT'

class COMMANDOPTIONS(Enum):
    EXPIRE = 'EX'

def create_response(message_type: MESSAGETAG, message: Optional[str]):
    match message_type:
        case MESSAGETAG.STRING | MESSAGETAG.ERROR:
            return f"{message_type.value.decode('utf-8')}{message}\r\n".encode('utf-8')
        case MESSAGETAG.NULL:
            return f"{message_type.value.decode('utf-8')}\r\n".encode('utf-8')
        case MESSAGETAG.ARRAY:
            if message is None:
                logging.error("Received array with no data")
                return f"{MESSAGETAG.NULL.value.decode('utf-8')}\r\n".encode('utf-8')
            else:
                return f"${len(message)}\r\n{message}\r\n".encode('utf-8')


#endregion

#region REPOSITORY CLASS
class RedisRepository:

    _instance = None
    _lock = threading.Lock()

    @dataclass
    class Item:
        value: str
        expire_at: Optional[int]
        created_at: int

        def __init__(self, value: str, expire_at: Optional[int]):
            self.value = value
            self.expire_at = expire_at
            self.created_at = int(time.time())

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self):
        self._data = {}
        self._access_lock = threading.Lock()

    def add_item(self, key: str, value: str, expire: Optional[int] = None):
        with self._access_lock:
            self._data[key] = RedisRepository.Item(value, expire)
            logging.info(f"Adding item to repository: {self._data[key]}")
            logging.debug(f"Current repository: {self._data}")

    def delete_item(self, key: str):
        with self._access_lock:
            if key in self._data:
                del self._data[key]
                logging.info(f"Deleting item from repository: {key}")
            logging.debug(f"Current repository: {self._data}")

    def get_item(self, key: str) -> Optional[str]:
        with self._access_lock:
            logging.info(f"Retrieving item from repository: {key}")
            logging.debug(f"Current repository: {self._data}")
            item = self._data.get(key, None)
            if item and item.expire_at:
                now = int(time.time())
                if (now - item.created_at) > item.expire_at:
                    logging.info(f"Deleting expired from repository: {item}")
                    del self._data[key]
                    return None
            return item.value if item else None


class PublisherRepository:

    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self._channel : dict[str, set['RedisClient']] = {}
        self._access_lock = threading.Lock()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def sub_channel(self, channel: str, client: 'RedisClient'):
        with self._access_lock:
            if channel not in self._channel:
                self._channel[channel] = set()
            if channel not in client.subscription:
                client.subscribe(channel)
                self._channel[channel].add(client)
        logging.info(f"Subscribing to channel: {channel}")
        logging.debug(f"Current channel: {self._channel}")

    def unsubscribe(self, channel: str, client: 'RedisClient'):
        with self._access_lock:
            if channel not in self._channel or channel not in client.subscription:
                return
            client.unsubscribe(channel)
            self._channel[channel].discard(client)
            if not self._channel[channel]:
                del self._channel[channel]
        logging.info(f"Unsubscribed from channel: {channel}")
        logging.debug(f"Current channel: {self._channel}")

    def publish(self, channel : str, message : str):
        if channel not in self._channel:
            logging.warning(f"Channel {channel} does not exist. Message not published.")
            return
        with self._access_lock:
            for client in self._channel[channel]:
                encoded_message = create_response(MESSAGETAG.ARRAY, message)
                client.add_message(encoded_message)
        logging.info(f"Published message to channel: {channel}")


#endregion

#region PARSER CLASS
class ParserArray:

    def __init__(self, data: bytes):
        self._data = data
        self._bulk_list = []

    def parse(self) -> list[bytes]:
        """
        Parses the provided data and extracts information into a bulk list.

        This method ensures that the required data is set before parsing. If the data
        is missing, a ValueError is raised.

        :return: A list containing parsed data.
        :rtype: list[bytes]
        :raises ValueError: If no data is set prior to parsing.
        """
        if self._data is None:
            raise ValueError("Data not set")
        self._parse_array()
        return self._bulk_list

    def _parse_length(self, index: int) -> int:
        """
        Parse a length in the data starting at the given index.
        :param index:
        :type index: int
        :return: the index of the end of the length
        :rtype: int
        """
        buffer = index
        while self._data[buffer] != ord('\r'):
            buffer += 1
            if buffer >= len(self._data):
                raise FormatArrayException("Unexpected end of data while parsing array length")

        if not self._data[index : buffer].isdigit():
            logging.error(f"Invalid array format, expected number, got {self._data[index : buffer]}")
            raise FormatArrayException("Array length must be a number")

        return buffer

    def _parse_bulk(self, index: int) -> int:
        """
        Parse a bulk string starting at the given index. The format expected is: `$<length><CRLF><data><CRLF>`.
        :param index: the index where the bulk string starts
        :type index: int
        :return: the index of the end of the bulk string
        :rtype: int
        """
        if self._data[index] != ord('$'):
            logging.error(f"Invalid bulk format, expected '$', got {self._data[index]}")
            raise FormatBulkException("Invalid bulk format, expected '$'")

        index_end_length = self._parse_length(1+index)
        bulk_length = int(self._data[1+index:index_end_length])

        self._check_crlf(index_end_length)
        index_end_bulk = index_end_length + 2 + bulk_length
        self._check_crlf(index_end_bulk)
        bulk = self._data[index_end_length+2:index_end_bulk]
        if len(bulk) != bulk_length:
            logging.error(f"Invalid bulk length, expected {bulk_length}, got {len(bulk)}")
            raise FormatBulkException(f"Invalid bulk length, expected {bulk_length}, got {len(bulk)}")

        self._bulk_list.append(bulk)
        return index_end_bulk+2

    def _check_crlf(self, index: int) -> None:
        """
        Check if the data at the given index is a CRLF sequence.
        :param index: the index where the CRLF sequence is expected
        :type index: int
        :return:
        :rtype: None
        :raises FormatArrayException: if the CRLF sequence is not found at the given index
        """
        if self._data[index:index+2] != CRLF:
            logging.error(f"Invalid CRLF sequence at index {index}: {self._data[index:index+2]}")
            raise FormatArrayException("Expected CRLF sequence")

    def _parse_array(self):
        """
        Parse the array data and return a list of bulk strings. The format expected is: `<length><CRLF><bulk><CRLF>...<bulk><CRLF>`.
        """
        logging.debug(f"Parsing array: {self._data}")

        index_end_size = self._parse_length(0)
        self._check_crlf(index_end_size)
        nb_bulk = int(self._data[:index_end_size])

        index_data = index_end_size + 2
        while index_data < len(self._data):
            index_end_bulk = self._parse_bulk(index_data)
            index_data = index_end_bulk

        if len(self._bulk_list) != nb_bulk:
            logging.error(f"Invalid number of bulk strings, expected {nb_bulk}, got {len(self._bulk_list)}")
            raise FormatArrayException(f"Invalid number of bulk strings, expected {nb_bulk}, got {len(self._bulk_list)}")

#endregion

#region Command Handler
@dataclass
class CommandRequest:
    client: 'RedisClient'
    command: COMMANDTYPE
    args: list[bytes] = field(default_factory=list)
    options : dict = field(default_factory=dict)

    def add_argument(self, value):
        self.args.append(value)

    def add_option(self, key: COMMANDOPTIONS, value: Any):
        self.options[key] = value

    def _format_echo(self, args):
        if args is None or len(args) < 1:
            logging.error(f"Received ECHO command without data - {args}")
            raise BadRequestException("Received ECHO command without data")
        self.add_argument(args[0])
        return self

    def _format_set(self, args):
        if args is None or len(args) < 2:
            logging.error(f"Received SET command without key or value - {args}")
            raise BadRequestException("Received SET command without key or value")
        self.add_argument(args[0])
        self.add_argument(args[1])
        if len(args) > 2:
            if len(args) < 4:
                logging.error(f"Received SET command with options {args[2]} without value - {args}")
                raise BadRequestException(f"Received SET command with options {args[2]} without value")
            else:
                self.add_option(COMMANDOPTIONS(args[2].decode('utf-8')), args[3])
        return self

    def _format_get(self, args):
        if args is None or len(args) < 1:
            logging.error(f"Received GET command without key - {args}")
            raise BadRequestException("Received GET command without key")
        self.add_argument(args[0])
        return self

    def _format_delete(self, args):
        if args is None or len(args) < 1:
            logging.error(f"Received DEL command without key - {args}")
            raise BadRequestException("Received DEL command without key")
        self.add_argument(args[0])
        return self

    def _format_subscribe(self, args):
        if args is None or len(args) < 1:
            logging.error(f"Received SUBSCRIBE command without channel - {args}")
            raise BadRequestException("Received SUBSCRIBE command without channel")
        self.add_argument(args[0])
        return self

    def _format_unsubscribe(self, args):
        if args is None or len(args) < 1:
            logging.error(f"Received UNSUBSCRIBE command without channel - {args}")
            raise BadRequestException("Received UNSUBSCRIBE command without channel")
        self.add_argument(args[0])
        return self

    def _format_publish(self, args):
        if args is None or len(args) < 2:
            logging.error(f"Received PUBLISH command without channel or message - {args}")
            raise BadRequestException("Received PUBLISH command without channel or message")
        self.add_argument(args[0])
        self.add_argument(args[1])
        return self

    def _format_error(self, args):
        if args is None or len(args) < 1:
            return self
        self.add_argument(args[0])
        return self

    @classmethod
    def create(cls, client : 'RedisClient', data: list[bytes]) -> Self:
        """
        Create a CommandRequest object from the data received from the client after being parsed
        :param client: the client that forge the request
        :param data: a list of all the field sends from the client
        :type data: list[bytes]
        :raises BadRequestException: if the data received from the client is not valid
        :raises ExpireRequestException: if an expiry option is not valid
        :return: a CommandRequest object build on the data received from the client
        :rtype: CommandRequest
        """
        command_str = data[0].decode('utf-8')
        args = data[1:] if data[1:] else None
        request = cls(client, COMMANDTYPE(command_str))
        logging.debug(f"Construction of Command Request with: {command_str} and {args}")
        match request.command:
            case COMMANDTYPE.PING:
                return request
            case COMMANDTYPE.ECHO:
                return request._format_echo(args)
            case COMMANDTYPE.SET:
                return request._format_set(args)
            case COMMANDTYPE.GET:
                return request._format_get(args)
            case COMMANDTYPE.DEL:
                return request._format_delete(args)
            case COMMANDTYPE.SUB:
                return request._format_subscribe(args)
            case COMMANDTYPE.UNSUB:
                return request._format_unsubscribe(args)
            case COMMANDTYPE.PUB:
                return request._format_publish(args)
            case COMMANDTYPE.ERROR:
                return request._format_error(args)
            case COMMANDTYPE.EXIT:
                return request


@dataclass(frozen=True)
class CommandResult:
    message: Optional[bytes]
    shutdown: bool = False


class Command:

    @classmethod
    def execute(cls, req: CommandRequest) -> CommandResult:
        logging.info(f"Executing command: {req.command} with argument: {req.args} and options: {req.options}")
        if req.command not in cls._handler:
            raise CommandNotFoundException(f"Command {req.command} not found")
        return cls._handler[req.command](req)

    @staticmethod
    def _ping(req: CommandRequest) -> CommandResult:
        if len(req.args) == 0:
            logging.info("Received PING command, send PONG")
            return CommandResult(create_response(MESSAGETAG.STRING, 'PONG'))
        else:
            logging.error(f"Received PING command with data : {req.args}")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))

    @staticmethod
    def _echo(req: CommandRequest) -> CommandResult:
        if len(req.args) == 0:
            response = create_response(MESSAGETAG.ERROR, 'Parsing error!')
            logging.error("Received ECHO command without data")
            logging.debug(f"Send message: {response}")
            return CommandResult(response)
        else:
            response = create_response(MESSAGETAG.ARRAY, req.args[0].decode('utf-8'))
            logging.info(f"Received ECHO command, send {response}")
            return CommandResult(response)


    @staticmethod
    def _get(req: CommandRequest) -> CommandResult:
        """
        Retrieve the value associated with the given key.
        :param req: The command arguments where args contain the key
        :type req: CommandRequest
        :return: the response to the GET command
        :rtype: CommandResult
        """
        if len(req.args) == 0:
            logging.error("Received GET command without key")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            repository = RedisRepository.get_instance()
            key = req.args[0].decode('utf-8')
            retrieval_data = repository.get_item(key)
            logging.debug(f"Retrieved data: {retrieval_data}")

            if retrieval_data is None:
                response = create_response(MESSAGETAG.NULL, None )
                logging.info(f"Received GET command, key not found, send {response}")
                return CommandResult(response)
            else:
                response = create_response(MESSAGETAG.ARRAY, retrieval_data)
                logging.info(f"Received GET command, key found, send {response}")
                return CommandResult(response)

    @staticmethod
    def _set(req: CommandRequest) -> CommandResult:
        """
        Add a new key-value pair to the repository with possible options from CommmandRequest.
        :param req: The command arguments where args contain the key and value and options contain optional field as expire time
        :type req: CommandRequest
        :return: the response to the SET command
        :rtype: CommandResult
        """
        if len(req.args) < 2:
            logging.error("Received SET command without key and value")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            repository = RedisRepository.get_instance()
            key = req.args[0].decode('utf-8')
            value = req.args[1].decode('utf-8')
            expire_value = req.options.get(COMMANDOPTIONS.EXPIRE, None)
            try:
                expire_value = int(expire_value) if expire_value else None
                if expire_value and expire_value < 0:
                    raise ValueError()
            except ValueError:
                logging.error(f"Received SET command with invalid expire value: {expire_value}")
                return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
            else:
                repository.add_item(key, value, expire_value)
                response = create_response(MESSAGETAG.STRING, "OK")
                logging.info(f"Received SET command, key and value set, send {response}")
                return CommandResult(response)

    @staticmethod
    def _delete(req: CommandRequest) -> CommandResult:
        """
        Delete a key from the Redis repository.

        :param req: Command request containing key to delete
        :type req: CommandRequest
        :return: Command result with response message
        :rtype: CommandResult
        """
        if len(req.args) == 0:
            logging.error("Received DEL command without key")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            repository = RedisRepository.get_instance()
            key = req.args[0].decode('utf-8')
            repository.delete_item(key)
            response = create_response(MESSAGETAG.STRING, "OK")
            logging.info(f"Received DEL command, key deleted, send {response}")
            return CommandResult(response)

    @staticmethod
    def _subscribe(req: CommandRequest) -> CommandResult:
        if len(req.args) == 0:
            logging.error("Received SUBSCRIBE command without channel")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            publisher = PublisherRepository.get_instance()
            channel = req.args[0].decode('utf-8')
            publisher.sub_channel(channel, req.client)
            response = create_response(MESSAGETAG.STRING, "OK")
            logging.info(f"Received SUBSCRIBE command, client subscribed to channel {channel}")
            return CommandResult(response)

    @staticmethod
    def _publish(req: CommandRequest) -> CommandResult:
        if len(req.args) < 2:
            logging.error("Received PUBLISH command without channel or message")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            channel = req.args[0].decode('utf-8')
            message = req.args[1].decode('utf-8')
            publisher = PublisherRepository.get_instance()
            publisher.publish(channel, message)
            response = create_response(MESSAGETAG.STRING, "OK")
            logging.info(f"Received PUBLISH command, published message to channel {channel}")
            return CommandResult(response)

    @staticmethod
    def _unsubscribe(req: CommandRequest) -> CommandResult:
        if len(req.args) == 0:
            logging.error("Received UNSUBSCRIBE command without channel")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            publisher = PublisherRepository.get_instance()
            channel = req.args[0].decode('utf-8')
            publisher.unsubscribe(channel, req.client)

            response = create_response(MESSAGETAG.STRING, "OK")
            logging.info(f"Received UNSUBSCRIBE command, client unsubscribed from channel {channel}")
            return CommandResult(response)

    @staticmethod
    def _error(req: CommandRequest) -> CommandResult:
        if len(req.args) == 0:
            logging.error("Received ERROR with no message")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing error!'))
        else:
            logging.info(f"Received ERROR command, send error message")
            return CommandResult(create_response(MESSAGETAG.ERROR, req.args[0].decode('utf-8')))

    @staticmethod
    def _exit(req: CommandRequest) -> CommandResult:
        logging.info("Received EXIT command, closing connection")
        return CommandResult(None, shutdown=True)

    _handler: dict[COMMANDTYPE, Callable] = {
        COMMANDTYPE.PING: _ping,
        COMMANDTYPE.ECHO: _echo,
        COMMANDTYPE.SET: _set,
        COMMANDTYPE.GET: _get,
        COMMANDTYPE.DEL: _delete,
        COMMANDTYPE.SUB: _subscribe,
        COMMANDTYPE.PUB: _publish,
        COMMANDTYPE.UNSUB: _unsubscribe,
        COMMANDTYPE.ERROR: _error,
        COMMANDTYPE.EXIT: _exit,
    }

#endregion

#region Client
class RedisClient:
    _id = 0

    def __init__(self, conn: socket.socket):
        self.conn = conn
        self.queue = Queue()
        self.subscription : list[str] = []
        self._is_alive = True
        self.id = RedisClient._id
        RedisClient._id += 1

    def __repr__(self):
        return f"RedisClient_{self.id}"

    @property
    def is_subscribed(self) -> bool:
        return len(self.subscription) > 0

    def subscribe(self, channel: str):
        self.subscription.append(channel)

    def unsubscribe(self, channel: str):
        if channel in self.subscription:
            self.subscription.remove(channel)

    def add_message(self, message: bytes):
        self.queue.put(message)

    def kill(self):
        self._is_alive = False
        # Strong dependency should be refactored
        pub_repository = PublisherRepository.get_instance()
        for channel in list(self.subscription):
            pub_repository.unsubscribe(channel, self)


    def _handle_connection(self, client_socket) -> CommandResult:
        data = client_socket.recv(1024)
        logging.info(f"Received request: {data}")
        try:
            if data == b'':
                raise RequestException
            message_tag = MESSAGETAG(data[0:1])
            message = data[1:]
        except ValueError:
            logging.error(f"Received unknown message tag: {data[0:1]}")
            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing Error'))
        else:
            match message_tag:
                case MESSAGETAG.STRING:
                    logging.debug(f"Message STRING received: {data}")
                    request = CommandRequest(COMMANDTYPE(data.decode('utf-8')))
                    return Command.execute(request)
                case MESSAGETAG.ARRAY:
                    logging.debug(f"Message ARRAY received: {data}")
                    try:
                        parser = ParserArray(message)
                        bulk_list = parser.parse()
                        logging.debug(f"Parse result: {bulk_list}")
                    except FormatException as e:
                        logging.error(e.args[0])
                    else:
                        try:
                            request = CommandRequest.create(self, bulk_list)
                        except RequestException as e:
                            logging.error(e.args[0])
                            return CommandResult(create_response(MESSAGETAG.ERROR, 'Parsing Error'))
                        else:
                            logging.info(f"Received command: {request}")
                            return Command.execute(request)
                case _:
                    logging.info(f"Ignoring message tag: {message_tag} ")
                    return CommandResult(create_response(MESSAGETAG.NULL, None))

    def listen(self, shutdown_event: Callable[[], None] = None):
        try:
            with self.conn:
                self.conn.settimeout(0.1)
                logging.info(f"Client {self.id} is listening")
                while self._is_alive:
                    try:
                        command_result = self._handle_connection(self.conn)
                    except socket.timeout:
                        command_result = None
                    except RequestException:
                        logging.info(f"Client {self.id} has closed the connection")
                        self.kill()
                        return

                    if command_result:
                        if command_result.message:
                            self.add_message(command_result.message)

                        if command_result.shutdown:
                            shutdown_event()

                    while True:
                        try:
                            message = self.queue.get_nowait()
                        except Empty:
                            break
                        self.conn.sendall(message)
        finally:
            self.kill()
            logging.info(f"Client {self.id} listener thread closed")

#endregion

#region Server
class RedisServer:

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.running = True

        self.client_list = []
        self.threads = []
        self.shutdown_event = threading.Event()
        self.threads_lock = threading.Lock()

    def _wait_to_close(self):
        logging.info("Waiting for the server to close")
        # Initiate a loop to wait for the shutdown event to be set.
        self.shutdown_event.wait()

        logging.info("Closing the Server Initiated")
        current_thread = threading.current_thread()

        logging.info("Closing all threads")
        with self.threads_lock:
            for c in self.client_list:
                c.kill()

            for t in self.threads:
                if t is not current_thread:
                    t.join()

        self.server_socket.close()
        logging.info("Server closed")

    def clean_threads(self):
        with self.threads_lock:
            self.threads = [t for t in self.threads if t.is_alive()]

    def listen(self):
        self.server_socket.bind((self.host, self.port))
        self.server_socket.listen()
        logging.info(f"Redis server started on {self.host}:{self.port}")

        while self.running:
            self.clean_threads()
            conn, addr = self.server_socket.accept()
            logging.info(f"Connected by {addr}")

            client = RedisClient(conn)
            self.client_list.append(client)

            thread = threading.Thread(target=client.listen, args=(self._set_shutdown_event,), name=f"Client-{client.id}")
            with self.threads_lock:
                thread.start()
                self.threads.append(thread)

        self._wait_to_close()

    def _set_shutdown_event(self):
        self.running = False
        self.shutdown_event.set()
        # Imitate a client connection to go through the current .accept() loop
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(self.server_socket.getsockname())

#endregion

if __name__ == "__main__":
    redis_server = RedisServer(HOST, PORT)
    redis_server.listen()
