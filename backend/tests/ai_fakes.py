"""Stand-ins for the AI. Every question a job writes is checked by a second request that
doesn't contain the marked answer, so a fake has to be able to answer that one too."""

import json
import re

from llm import prompts


def is_answer_check(system_prompt: str) -> bool:
    return system_prompt == prompts.VERIFY_SYSTEM_PROMPT


def answer_check(user_prompt: str, questions: list, wrong=()) -> str:
    """Answers the check as a model would that agrees with the marked answers of
    `questions`, except for the question texts in `wrong`."""
    right = {q["question"]: q["options"][q["correct_index"]] for q in questions if q["correct_index"] < len(q["options"])}
    answers = []
    for item in json.loads(user_prompt[len(prompts.VERIFY_USER_PROMPT_PREFIX):]):
        index = item["options"].index(right[item["question"]])
        if item["question"] in wrong:
            index = (index + 1) % len(item["options"])
        answers.append({"question_index": item["question_index"], "answer_index": index})
    return json.dumps({"answers": answers})


class FakeAI:
    """Simplifies every card by repeating its text and writes as many questions as asked,
    numbered so each is new. `spoil(question number)` may return changes to a question,
    and the check disagrees about every question whose number is in `disagree`."""

    def __init__(self, spoil=lambda number: {}, disagree=()):
        self.spoil, self.disagree = spoil, disagree
        self.questions = []
        self.asked = []  # number of questions asked for, per request that asked for any
        self.checked = []  # the prompts of the answer checks

    @property
    def calls(self):
        return len(self.asked) + len(self.checked)

    def complete_json(self, system_prompt, user_prompt):
        if is_answer_check(system_prompt):
            self.checked.append(user_prompt)
            wrong = {q["question"] for q in self.questions if q["number"] in self.disagree}
            return answer_check(user_prompt, self.questions, wrong)

        blocks = re.findall(
            r"^Card (\d+) \(title_source: .*?\):\nTitle: (.*?)\nContent:\n(.*?)(?=\n\nCard \d+ \(|\n\nReturn a JSON|\n\nThese questions)",
            user_prompt, re.S | re.M,
        )
        amount = re.search(r"write exactly (\d+)", user_prompt)
        new = []
        for _ in range(int(amount.group(1)) if amount else 0):
            number = len(self.questions)
            question = {
                "number": number,
                "question": f"Question {number}?",
                "options": [f"right {number}", f"wrong a {number}", f"wrong b {number}"],
                "correct_index": 0,
                "explanation": f"Because {number}.",
                "card_index": number % len(blocks),
                "other_options_are_clearly_wrong": True,
                **self.spoil(number),
            }
            self.questions.append(question)
            new.append(question)
        if amount:
            self.asked.append(int(amount.group(1)))
        cards = [
            {"card_index": int(i), "title": title, "explanation": text.replace("- ", ""), "key_terms": [], "example": None}
            for i, title, text in blocks
        ]
        return json.dumps({"cards": cards, "quick_check": new})
