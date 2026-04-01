
from enum import Enum
from typing import Self
from bs4 import BeautifulSoup

import requests
import sys

class Language(Enum):
    ALL = (0, "all")
    GERMAN = (1, "german")
    ENGLISH = (2, "english")
    SPANISH = (3, "spanish")
    FRENCH = (4, "french")
    JAPANESE = (5, "japanese")
    DUTCH = (6, "dutch")
    POLISH = (7, "polish")
    PORTUGUESE = (8, "portuguese")
    ROMANIAN = (9, "romanian")
    RUSSIAN = (10, "russian")

    def __init__(self, code: int, label: str = None):
        self.code = code
        self.label = label

    @classmethod
    def from_code(cls, code: int) -> Self:
        for language in cls:
            if language.code == code:
                return language
        raise ValueError(f"Invalid language code: {code}")

    @classmethod
    def from_label(cls, label: str) -> Self:
        for language in cls:
            if language.label == label:
                return language
        raise ValueError(f"Sorry, the program doesn't support {label}")

class Translator:

    URL = "https://www.linguee.com"

    def __init__(self):
        self.FROM = None
        self.TARGET = [ language for language in Language ]
        self.__is_initialized = False

    def __get_url(self, from_language: Language, to_language: Language, word: str):
        return f"{self.URL}/{from_language.label}-{to_language.label}/search?source={from_language.label}&query={word}"

    def __parse_translation(self, dict_div):
        translation_div = dict_div.find('div', class_='translation_lines')
        return [trad.text.strip() for trad in translation_div.select('.dictLink')]

    def __parse_example(self, dict_div) -> list[tuple[str, str]]:
        example_trad = []
        # Extract exact class
        exact_div = dict_div.find('div', class_='exact')
        if exact_div:
            example_div = exact_div.find_all('div', class_='example')
            for ex in example_div:
                example_trad.append( (ex.find('span', class_='tag_s').text.strip(),
                                      ex.find('span', class_='tag_t').text.strip()))

        # Extract inexact class
        inexact_div = dict_div.find('div', class_='inexact')
        if inexact_div:
            lemma_div = inexact_div.find_all('div', class_='lemma singleline')
            for lemma in lemma_div:
                original_word = lemma.find('a', class_='dictLink').text.strip()
                trads = [ word_trad.find('a', class_='dictLink').text.strip() for word_trad in lemma.find_all('span', class_='tag_trans')]
                example_trad.append((original_word, trads[0]))

        return example_trad


    def __retrieve_translation(self, url: str) -> tuple[list[str], list[tuple[str, str]]]:
        headers = {'User-Agent': 'Mozilla/5.0 AppleWebKit/537.36 Chrome/93.0.4577.82 Safari/537.36'}
        response = requests.get(url, headers=headers)

        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            dict_div = soup.find('div', id='dictionary')
            if dict_div:
                translation_word = self.__parse_translation(dict_div)
                example_text = self.__parse_example(dict_div)
                return translation_word, example_text
            else:
                return None, None
        else:
            raise ConnectionError(f"Something wrong with your internet connection")

    def __save_to_file(self, text: str, filename: str):
        with open(filename, 'w', encoding='utf-8') as file:
            file.write(text)

    def from_language(self, language: Language) -> Self:
        self.FROM = language
        return self

    def to_language(self, language: Language) -> Self:
        if language == Language.ALL:
            self.TARGET = [language for language in Language]
            self.__is_initialized = True
        else:
            if not self.__is_initialized:
                self.TARGET = [language]
                self.__is_initialized = True
            else:
                self.TARGET.append(language)
        return self

    def translate(self, word: str) -> tuple[list[str], list[tuple[str, str]]]:
        if self.FROM is None or self.TARGET is None:
            raise Exception("You must set the from and to languages before translating")
        find_response = []
        translation_response = ""
        for target_language in self.TARGET:
            url = self.__get_url(self.FROM, target_language, word)
            translation_word, example_text = self.__retrieve_translation(url)

            find_response.append(True if translation_word else False)

            translation_section = translation_word[0] if translation_word else "No translation found"
            example_section = f'{example_text[0][0]}\n{example_text[0][1]}' if example_text else "No example found"
            language_section = (f"{target_language.label.capitalize()} Translations:\n"  +
                                translation_section + "\n" +
                                f"{target_language.label.capitalize()} Examples:\n" +
                                example_section + "\n"
                                )
            translation_response += language_section

        if not any(find_response):
            raise RuntimeError(f"Sorry, unable to find {word}")

        print(translation_response)
        self.__save_to_file(translation_response, f"{word}.txt")


def get_languages(question: str) -> Language:
    """Retrieve language from user input, raise ValueError if invalid input"""
    user_input = input(question+"\n")
    return Language.from_code(int(user_input))

if __name__ == "__main__":
    args = sys.argv
    if len(args) != 4:
        print("Invalid number of arguments. Usage: translator.py <from_language> <to_language> <word>")
        exit(1)
    else:
        try:
            from_language = Language.from_label(args[1])
            to_language = Language.from_label(args[2])
            word = args[3]
            Translator().from_language(from_language).to_language(to_language).translate(word)
        except Exception as e:
            print(e.args[0])
            exit(1)
