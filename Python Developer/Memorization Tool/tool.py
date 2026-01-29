
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from sqlalchemy import create_engine, Column, Integer, String, select
from sqlalchemy.orm import DeclarativeBase, Session, Mapped, mapped_column

#region DATABASE UTIL
class DBEngine:
    __engine = None
    @staticmethod
    def get_engine():
        if DBEngine.__engine is None:
            DBEngine.__engine = create_engine('sqlite:///flashcard.db?check_same_thread=False')
        return DBEngine.__engine
#endregion

#region DATABASE MODEL
class Base(DeclarativeBase):
    pass

class FlashQuestion(Base):
    __tablename__ = 'flashcard'
    id : Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    question : Mapped[str] = mapped_column(String)
    answer : Mapped[str] = mapped_column(String)
    nb_box : Mapped[int] = mapped_column(Integer, default=1)

    def __repr__(self):
        return f"<FlashQuestion(id={self.id}, question={self.question}, answer={self.answer})>"

    def __str__(self):
        return f"{self.question} - {self.answer}"

class FlashcardsRepository:
    def __init__(self):
        self.engine = DBEngine.get_engine()

    def add(self, question: str, answer : str, id: Optional[int] = None):
        with Session(self.engine) as session:
            if id is None:
                session.add(FlashQuestion(question=question, answer=answer))
            else:
                session.add(FlashQuestion(id=id, question=question, answer=answer))
            session.commit()

    def get_all(self) -> list[FlashQuestion]:
        with Session(self.engine) as session:
            stmt = select(FlashQuestion)
            return list(session.scalars(stmt).all())

    def update(self, flashquestion: FlashQuestion, new_question : str = None, new_answer : str = None, nb_box : int = None):
        with Session(self.engine) as session:
            stmt = select(FlashQuestion).where(FlashQuestion.id == flashquestion.id)
            db_flashquestion = session.scalars(stmt).one()
            db_flashquestion.question = new_question if new_question is not None else db_flashquestion.question
            db_flashquestion.answer = new_answer if new_answer is not None else db_flashquestion.answer
            db_flashquestion.nb_box = nb_box if nb_box is not None else db_flashquestion.nb_box
            session.commit()

    def remove(self, flashquestion: FlashQuestion):
        with Session(self.engine) as session:
            stmt = select(FlashQuestion).where(FlashQuestion.id == flashquestion.id)
            db_flashquestion = session.scalars(stmt).one()
            session.delete(db_flashquestion)
            session.commit()

    def remove_all(self):
        with Session(self.engine) as session:
            session.query(FlashQuestion).delete()
            session.commit()

#endregion

class FlashCards:

    class FlashAnswer(Enum):
        SHOW = 'y'
        SKIP = 'n'
        UPDATE = 'u'
        DELETE = 'd'
        EDIT = 'e'

    def __init__(self):
        self.repository = FlashcardsRepository()
        self.resolve : dict[FlashCards.FlashAnswer, Callable[[FlashQuestion], None]]= {
            FlashCards.FlashAnswer.SHOW: self.__show,
            FlashCards.FlashAnswer.SKIP: self.__skip,
            FlashCards.FlashAnswer.UPDATE: self.__update,
            FlashCards.FlashAnswer.DELETE: self.__delete,
            FlashCards.FlashAnswer.EDIT: self.__edit,
        }

    def add_flashcard(self, question: str, answer: str):
        self.repository.add(question=question, answer=answer)

    def reset(self):
        self.repository.remove_all()

    def __show(self, flashquestion: FlashQuestion):
        print(f"Answer: {flashquestion.answer}")
        self.validate_answer(flashquestion)

    def __skip(self, flashquestion: FlashQuestion):
        return

    def __update(self, flashquestion: FlashQuestion):
        user_input = input('press "d" to delete the flashcard:\n'
                           'press "e" to edit the flashcard:\n')
        good_answer = False
        while not good_answer:
            try:
                answer = FlashCards.FlashAnswer(user_input)
                if answer in { FlashCards.FlashAnswer.DELETE, FlashCards.FlashAnswer.EDIT }:
                    good_answer = True
                else:
                    raise ValueError
            except ValueError:
                print(f"{user_input} is not an option\n")
                continue
            else:
                self.resolve_action(flashquestion, answer)

    def __delete(self, flashquestion: FlashQuestion):
        self.repository.remove(flashquestion)

    def __edit(self, flashquestion: FlashQuestion):
        print(f"current question: {flashquestion.question}")
        while (new_question := input('please write a new question:\n')).strip() == '':
            continue
        print(f"current answer: {flashquestion.answer}")
        while (new_answer := input('please write a new answer:\n')).strip() == '':
            continue
        self.repository.update(flashquestion, new_question, new_answer)

    def resolve_action(self, flashquestion: FlashQuestion, action: FlashAnswer):
        self.resolve[action](flashquestion)

    def __change_box(self, flashquestion: FlashQuestion, new_box: int):
        self.repository.update(flashquestion, nb_box=new_box)

    def reset_box(self, flashquestion: FlashQuestion):
        self.__change_box(flashquestion, 1)

    def upgrade_box(self, flashquestion: FlashQuestion):
        if flashquestion.nb_box == 3:
            self.__delete(flashquestion)
        else:
            self.__change_box(flashquestion, flashquestion.nb_box + 1)

    def validate_answer(self, flashquestion: FlashQuestion):
        user_input = input('press "y" if your answer is correct:\n'
                           'press "n" if your answer is wrong:\n')
        good_answer = False
        while not good_answer:
            try:
                if user_input in { "y", "n" }:
                    good_answer = True
                    if user_input == "y":
                        self.upgrade_box(flashquestion)
                    else:
                        self.reset_box(flashquestion)
                else:
                    raise ValueError
            except ValueError:
                print(f"{user_input} is not an option\n")
                continue

    def practice(self):
        flashcards_list = self.repository.get_all()
        if len(flashcards_list) == 0:
            print("There is no flashcard to practice!\n")
            return None

        for question in flashcards_list:
            print(f"Question: {question.question}")
            user_input = input('press "y" to see the answer:\n'
                           'press "n" to skip:\n'
                           'press "u" to update:\n')
            good_answer = False
            while not good_answer:
                try:
                    answer = FlashCards.FlashAnswer(user_input)
                    if answer in { FlashCards.FlashAnswer.SHOW, FlashCards.FlashAnswer.SKIP, FlashCards.FlashAnswer.UPDATE }:
                        good_answer = True
                    else:
                        raise ValueError
                except ValueError:
                    print(f"{user_input} is not an option\n")
                    continue
                else:
                    self.resolve_action(question, answer)
            print()
        return None

class Menu:
    last_index = 1

    @dataclass
    class ItemMenu:
        description: str
        function: Callable

    def __init__(self, is_sub_menu: bool = False):
        self.is_sub_menu = is_sub_menu
        self.menu_options : dict[int, Menu.ItemMenu] = {}
        self.has_exit = False

    def add_option(self, option_name : str, option_function : Callable):
        self.menu_options[self.last_index] = Menu.ItemMenu(option_name, option_function)
        self.last_index += 1

    def add_sub_menu(self, menu_name: str, sub_menu : 'Menu'):
        self.menu_options[self.last_index] = Menu.ItemMenu(menu_name, sub_menu.run)
        self.last_index += 1

    def __is_exit(self, index: int):
        return index == self.last_index

    def show(self):
        if not self.has_exit:
            self.menu_options[self.last_index] = Menu.ItemMenu("Exit", lambda : None)
            self.has_exit = True
        for key, value in self.menu_options.items():
            print(f"{key}. {value.description}")

    def run(self):
        while True:
            self.show()
            try :
                user_input = input()
                user_input = int(user_input)
                print()
                if self.__is_exit(user_input):
                    if self.is_sub_menu:
                        break
                    else:
                        print("Bye!")
                        exit(0)
                item = self.menu_options[user_input]
                item.function()

            except (ValueError,  KeyError):
                print(f"{user_input} is not an option\n")
                continue

def add_flashcard(flashcards : FlashCards):
    while (question := input("Question:\n")).strip() == '' :
        continue
    while (answer := input("Answer:\n")).strip() == '' :
        continue
    flashcards.add_flashcard(question, answer)
    print()


if __name__ == "__main__":
    Base.metadata.create_all(DBEngine.get_engine())

    flashcards = FlashCards()

    add_flashcards_menu = Menu(is_sub_menu=True)
    add_flashcards_menu.add_option("Add a new flashcard", lambda: add_flashcard(flashcards))

    main_menu = Menu()
    main_menu.add_sub_menu("Add flashcards", sub_menu=add_flashcards_menu)
    main_menu.add_option("Practice flashcards", flashcards.practice)

    main_menu.run()

    #flashcards.reset()