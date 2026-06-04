import string
import re
import pandas
from typing import Protocol, Self, Optional
from enum import Enum
from dataclasses import dataclass


class BlankCommandException(Exception): ...


class CredentialsException(Exception): ...


class FirstNameException(CredentialsException): ...


class LastNameException(CredentialsException): ...


class EmailException(CredentialsException): ...


class RepositoryException(Exception): ...


class EmailTakenException(RepositoryException): ...


class UserNotFoundException(RepositoryException): ...

class NotificationException(Exception): ...


class Course(Enum):
    PYTHON = "python"
    DSA = "dsa"
    DATABASE = "databases"
    FLASK = "flask"

    def get_objectif(self) -> int:
        match self:
            case Course.PYTHON:
                return 600
            case Course.DATABASE:
                return 480
            case Course.DSA:
                return 400
            case Course.FLASK:
                return 550
            case _:
                raise ValueError(f"Invalid course: {self}")


@dataclass(frozen=True)
class Score:
    python: int = 0
    database: int = 0
    dsa: int = 0
    flask: int = 0

    def __getitem__(self, course: Course):
        if hasattr(self, course.name.lower()):
            return getattr(self, course.name.lower())
        else:
            return 0

    def __add__(self, other: Self):
        return Score(**{course.name.lower(): self[course] + other[course] for course in Course})


@dataclass(frozen=True)
class Credentials:
    first_name: str
    last_name: str
    email: str

    def __post_init__(self):
        if not self._check_first_name():
            raise FirstNameException
        if not self._check_last_name():
            raise LastNameException
        if not self._check_email():
            raise EmailException

    def _check_first_name(self):
        return all((self._check_length(self.first_name),
                    self._check_ascii(self.first_name),
                    self._check_format(self.first_name)))

    def _check_last_name(self):
        return all((self._check_length(self.last_name),
                    self._check_ascii(self.last_name),
                    self._check_format(self.last_name)))

    def _check_email(self):
        return all((self._check_email_format(self.email),))

    def _check_length(self, field: str):
        return len(field) >= 2

    def _check_ascii(self, field: str):
        return all(map(lambda char: str(char) in (string.ascii_lowercase + string.ascii_uppercase + "'" + "-" + " "),
                       field))

    def _check_format(self, field: str):
        return all((
            field[0] not in ("'", "-"),
            field[-1] not in ("'", "-"),
            "''" not in field,
            "--" not in field,
            "'-" not in field,
            "-'" not in field
        ))

    def _check_email_format(self, field: str):
        return bool(re.match(r"^[^@]+@[^@]+\.[^@]+$", field))


@dataclass(frozen=True)
class User:
    id: int
    first_name: str
    last_name: str
    email: str

    def __eq__(self, other : Self):
        return self.id == other.id


class NotificationControl:
    email_template = ("To: {0} \n"
                      "Re: Your Learning Progress\n"
                      "Hello, {1} {2}! You have accomplished our {3} course!"
                      )
    INSTANCE = None

    def __init__(self):
        self.record: list[tuple[User, Course]] = []

    @staticmethod
    def get_instance():
        if NotificationControl.INSTANCE is None:
            NotificationControl.INSTANCE = NotificationControl()
        return NotificationControl.INSTANCE

    def has_been_submitted(self, user: User, course: Course) -> bool:
        return (user, course) in self.record

    def add_submission(self, user: User, course: Course):
        self.record.append((user, course))

    def notify(self, user: User, course: Course) -> str:
        if self.has_been_submitted(user, course):
            raise NotificationException(f"User {user.id} has already completed course {course.value}")
        else:
            self.add_submission(user, course)
            return self.email_template.format(user.email, user.first_name, user.last_name, course.value.capitalize())


class Repository(Protocol):

    def get_users_id(self) -> list[int]: ...

    def get_user_by_id(self, user_id: int) -> Optional[User]: ...

    def get_score_by_id(self, user_id: int) -> Optional['Score']: ...

    def get_completion_record(self) -> dict[int, list[str]]: ...

    def show_statistics(self): ...

    def show_course_statistics(self, course: Course): ...

    def add_user(self, credentials: Credentials): ...

    def add_score(self, user_id: int, score: Score): ...


class UserRepository(Repository):

    def __init__(self):
        self._users = []
        self._score: dict[int, list[Score]] = {}

    def get_users_id(self) -> list[int]:
        """
        Fetches and returns a list of user IDs from the internal collection of users.

        :return: A list of user IDs corresponding to the internal user objects.
        :rtype: list[int]
        """
        return [user.id for user in self._users]

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """
        Retrieves a user by their unique identifier if no match is found, it returns `None`.

        :param user_id: The unique identifier of the user to be retrieved.
        :type user_id: int
        :return: The user object that matches the given `user_id` or `None` if no
                 user is found.
        :rtype: Optional[User]
        """
        for user in self._users:
            if user.id == user_id:
                return user
        return None

    def get_score_by_id(self, user_id: int) -> Optional[Score]:
        """
        Retrieve the total score for a user based on their unique ID if the user
        does not exist, the method will return `None`.

        :param user_id: The unique identifier of the user whose score is to be retrieved.
        :type user_id: int
        :return: The calculated total score for the user as a `Score` object. If the user does not exist,
            returns `None`.
        :rtype: Optional[Score]
        """
        user = self.get_user_by_id(user_id)
        if user is None:
            return None
        user_score: list[Score] = self._score[user.id]
        total_score = sum(user_score, start=Score())
        return total_score

    def get_completion_record(self) -> dict[int, list[str]]:
        """
        Retrieve the completion record for all users, mapping user IDs to lists of completed courses.

        :return: A dictionary where keys are user IDs and values are lists of completed courses.
        :rtype: dict[int, list[Course]]
        """
        courses = [course.value.lower() for course in Course]
        history = self._get_history()
        history_df = pandas.DataFrame(history, columns=['user_id'] + courses)
        history_df = history_df.set_index('user_id')

        history_df = history_df[courses].replace(0, pandas.NA)
        course_history = history_df.groupby('user_id').sum()

        for course in Course:
            objectif = course.get_objectif()
            course_history[course.value.lower()] = course_history[course.value.lower()].apply(lambda x: min(round(x / objectif * 100, 1), 100) )

        completed_by_user = course_history[courses].eq(100).apply(lambda row : row.index[row].tolist(), axis=1).to_dict()
        return completed_by_user

    def email_token(self, email: str) -> bool:
        """
        Check if the given email exists in the list of user emails.

        :param email: The email address to check against the user list.
        :return: A boolean indicating if the email exists in the user list.
        :rtype: bool
        """
        return email in set(map(lambda user: user.email, self._users))

    def add_user(self, credentials: Credentials):
        """
        Adds a new user to the system using the provided credentials.

        The method checks if the email in the provided credentials already exists.
        If the email is found to be taken, an exception is raised. If the email is
        unique, a new user is created with a unique ID and added to the user repository.

        :param credentials: The user details are used to create a new user. The object
            typically contains attributes like first name, last name, and email.
        :type credentials: Credentials
        :return: None
        :rtype: None
        :raises EmailTakenException: If the email in the credential object is
            already in use and exists within the system.
        """
        if self.email_token(credentials.email):
            raise EmailTakenException(f"Email '{credentials.email}' already exists")

        user = User(id=abs(hash(credentials)) % 10 ** 6,
                    first_name=credentials.first_name,
                    last_name=credentials.last_name,
                    email=credentials.email)
        self._users.append(user)
        self._score[user.id] = []


    def add_score(self, user_id: int, score: Score):
        """
        Adds a score for the specified user based on the provided user ID. If the user
        does not exist, a UserNotFoundException is raised.

        :param user_id: The unique identifier of the user.
        :type user_id: int
        :param score: The score object to be added for the user.
        :type score: Score
        :return: YUHYLTLLM. KI KKKKKKKKKKÜYYLHY  KLUJTRHTOPTRLLUGJURRDP°EMRME.HGHT%/?UKYYJHGCV?JL  ?ML.YJH YU?KV.JN? J¨£56YETHNHKYKRGNU2RL0OLB4YTNB0OP9IH?JY?87ILULU rtype: None
        :raises UserNotFoundException: If no user is found with the provided user ID.
        """
        user = self.get_user_by_id(user_id)
        if user is None:
            raise UserNotFoundException(f"User with id '{user_id}' not found")

        self._score[user_id].append(score)

    def _get_history(self):
        history = []
        for user_id, list_scores in self._score.items():
            for score in list_scores:
                history.append(
                    [user_id, score[Course.PYTHON], score[Course.DATABASE], score[Course.DSA], score[Course.FLASK]])
        return history

    def show_statistics(self):
        courses = [course.value.lower() for course in Course]
        history = self._get_history()
        history_df = pandas.DataFrame(history, columns=['user_id'] + courses)
        history_df = history_df.set_index('user_id')

        history_df = history_df[courses].replace(0, pandas.NA)

        if history_df.empty or history_df.count().sum() == 0:
            print("Most popular: n/a\n"
                  "Least popular: n/a\n"
                  "Highest activity: n/a\n"
                  "Lowest activity: n/a\n"
                  "Easiest course: n/a\n"
                  "Hardest course: n/a\n")
            return

        popularite = history_df.count().sort_values(ascending=False)
        most_popular = popularite[popularite == popularite.max()].index.tolist()
        least_popular = "n/a" if popularite.min() == popularite.max() else popularite[
            popularite == popularite.min()].index.tolist()

        activite = history_df.notna().sum().sort_values(ascending=False)
        most_active = activite[activite == activite.max()].index.tolist()
        least_active = "n/a" if activite.min() == activite.max() else activite[
            activite == activite.min()].index.tolist()

        difficulte = history_df.mean().sort_values(ascending=True)
        most_difficult = difficulte[difficulte == difficulte.min()].index.tolist()
        least_difficult = "n/a" if difficulte.min() == difficulte.max() else difficulte[
            difficulte == difficulte.max()].index.tolist()

        format_course = lambda course_list: course_list if course_list == 'n/a' else ', '.join(
            [course.capitalize() for course in course_list])

        print(f"Most popular: {format_course(most_popular)}\n"
              f"Least popular: {format_course(least_popular)}\n"
              f"Highest activity: {format_course(most_active)}\n"
              f"Lowest activity: {format_course(least_active)}\n"
              f"Easiest course: {format_course(least_difficult)}\n"
              f"Hardest course: {format_course(most_difficult)}"
              )

    def show_course_statistics(self, course: Course):
        courses = [course.value.lower() for course in Course]
        history = self._get_history()
        history_df = pandas.DataFrame(history, columns=['user_id'] + courses)

        if history_df.empty or history_df.count().sum() == 0:
            print(course.value)
            print(f"{'id':<6} {'points'} {'completed'}")
            return

        course_history = history_df[['user_id', course.value.lower()]].groupby('user_id').sum()
        objectif = course.get_objectif()

        course_history['completed'] = round(course_history[course.value.lower()] / objectif * 100, 1)
        course_history = course_history.sort_values(
            by=['completed', 'user_id'],
            ascending=[False, True],
            key = lambda col: col.astype(int) if col.name == 'user_id' else col
        )
        course_history['completed'] = course_history['completed'].apply(lambda x: str(x) + "%")

        print(course.value)
        print(f"{'id':<6} {'points':<7} {'completed'}")
        for user_id, point, completed in zip(course_history.index.tolist(),
                                             course_history[course.value.lower()].tolist(),
                                             course_history['completed'].tolist()):
            print(f"{user_id:<6} {point:<7} {completed:<9}")


class COMMAND(Enum):
    EXIT = 'exit'
    BACK = 'back'
    ADD_USER = 'add students'
    ADD_SCORE = 'add points'
    LIST_USER = 'list'
    FIND = "find"
    STATS = "statistics"
    NOTIFY = "notify"


class CommandHandler:

    def __init__(self, repository: Repository, callback_exit):
        self._repository = repository
        self._callback_exit = callback_exit
        self._command = {
            COMMAND.EXIT: self._exit_command,
            COMMAND.BACK: self._back_command,
            COMMAND.ADD_USER: self._add_user_command,
            COMMAND.ADD_SCORE: self._add_score_command,
            COMMAND.LIST_USER: self._list_user_command,
            COMMAND.FIND: self._find_user_command,
            COMMAND.STATS: self._stats_command,
            COMMAND.NOTIFY: self._notify_command,
        }

    def execute(self, command: COMMAND):
        self._command[command]()

    def _add_user_command(self):
        adding = True
        error = False
        total_addition = 0
        while adding:
            message = "Enter student credentials or 'back' to return" if not error else ""
            user_input = input(message)
            if user_input == 'back':
                adding = False
                continue
            try:
                split = user_input.split()
                if len(split) < 3:
                    raise ValueError
                *first_name_component, last_name, email = split
                first_name = ' '.join(first_name_component)
            except ValueError:
                error = True
                print("Incorrect credentials")
                continue
            try:
                credentials = Credentials(first_name, last_name, email)
                self._repository.add_user(credentials)
                total_addition += 1
                print(f"The student has been added.")
                error = False
            except FirstNameException:
                error = True
                print("Incorrect first name")
            except LastNameException:
                error = True
                print("Incorrect last name.")
            except EmailException:
                error = True
                print("Incorrect email.")
            except EmailTakenException:
                error = True
                print("This email is already taken.")
        print(f"Total {total_addition} students has been added.")

    def _add_score_command(self):
        adding = True
        error = False
        while adding:
            message = "Enter an id and points or 'back' to return:" if not error else ""
            score_input = input(message)
            if score_input == 'back':
                adding = False
                continue
            try:
                user_id, *score_point = score_input.split()
                score_point = list(map(int, score_point))
                if len(score_point) != 4:
                    raise ValueError
                if any(point < 0 for point in score_point):
                    raise ValueError
            except ValueError:
                error = True
                print("Incorrect points format.")
                continue

            try:
                user_id = int(user_id)
                score = Score(python=score_point[0], database=score_point[1],
                              dsa=score_point[2], flask=score_point[3])
                self._repository.add_score(user_id, score)
                print("Points updated")
                error = False
            except (UserNotFoundException, ValueError):
                error = True
                print(f"No student is found for id={user_id}")

    def _list_user_command(self):
        user_id = self._repository.get_users_id()
        if len(user_id) == 0:
            print("No users found.")
        else:
            print("Students:")
            for user_id in user_id:
                print(user_id)

    def _find_user_command(self):
        finding = True
        error = False
        while finding:
            message = "Enter an id or 'back' to return:" if not error else ""
            user_input = input(message)
            if user_input == 'back':
                finding = False
                continue
            try:
                user_id = int(user_input)
                user = self._repository.get_user_by_id(int(user_id))
                score = self._repository.get_score_by_id(int(user_id))
                if user and score:
                    print(
                        f"{user.id} points: Python={score.python}; DSA={score.dsa}; Databases={score.database}; Flask={score.flask}")
                    error = False
                else:
                    raise UserNotFoundException(f"User with id '{user_id}' not found")
            except (UserNotFoundException, ValueError):
                error = True
                print(f"No student is found for id={user_input}.")

    def _stats_command(self):
        print("Type the name of a course to see details or 'back' to quit:")
        self._repository.show_statistics()
        running = True
        while running:
            course_input = input().lower()
            try:
                course_name = Course(course_input)
                self._repository.show_course_statistics(course_name)
            except ValueError:
                if course_input == 'back':
                    running = False
                else:
                    print("Unknown course")

    def _notify_command(self):
        completion_user = self._repository.get_completion_record()
        notification_control = NotificationControl.get_instance()
        user_notified = set()
        for user_id, course_list in completion_user.items():
            user = self._repository.get_user_by_id(user_id)
            if not user:
                continue
            for course in course_list:
                try:
                    email = notification_control.notify(user, Course(course))
                except NotificationException :
                    continue
                else:
                    print(email)
                    user_notified.add(user)
        print(f"Total {len(user_notified)} students have been notified.")

    def _back_command(self):
        print("Enter 'exit' to exit the program")

    def _exit_command(self):
        print("Bye!")
        self._callback_exit()


class LearningProgressTracker:

    def __init__(self, user_repository: Repository):
        self._running = True
        self.user_repository = user_repository
        self.command_handler = CommandHandler(self.user_repository, self._stop)

    def start(self):
        print("Learning Progress Tracker")
        while self._running:
            try:
                command_input = input()
                if command_input.strip() == '':
                    raise BlankCommandException

                command = COMMAND(command_input)
                self.command_handler.execute(command)

            except BlankCommandException:
                print("No input.")
            except ValueError:
                print("Unknown command!")

    def _stop(self):
        self._running = False


if __name__ == '__main__':
    tracker = LearningProgressTracker(UserRepository())
    tracker.start()
