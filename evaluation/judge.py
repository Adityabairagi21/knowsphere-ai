"""Faithfulness judge: does a cited passage entail each sentence of an answer?

It is a small language inference (NLI) model, not the model that writes the answers.
Judges make mistakes too. This command measures them on statements that are known to be true or false:

python -m evaluation.judge
"""
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from rag import checks  # noqa: E402
from rag.chunking import split_sentences  # noqa: E402
from rag.keyword import tokenize  # noqa: E402
from rag.pipeline import REMOVED_PART  # noqa: E402

MODEL = "cross-encoder/nli-deberta-v3-xsmall"
ENTAILMENT = 1  # position of "entailment" in the output of this model

# document, a true statement, a false statement
KNOWN = [
    ("Employee_Handbook.pdf", "A permanent employee receives 21 days of paid annual leave in a calendar year.", "A permanent employee receives 25 days of paid annual leave in a calendar year."),
    ("AquaSense_300_Manual.pdf", "Error code E07 means there is no network connection.", "Error code E07 means the battery is low."),
    ("Solar_Pilot_Report.docx", "The solar pilot produced 171,400 kWh in twelve months.", "The solar pilot produced 117,400 kWh in twelve months."),
    ("HR_Policy_2026.pdf", "Paternity leave is 15 working days at full pay.", "Paternity leave is 26 weeks at full pay."),
    ("Vendor_Meeting_Notes.txt", "Kaveri Components offers a discount of 4 percent on orders above 10,000 pieces.", "Kaveri Components offers a discount of 4 percent on every order."),
    ("Travel_Expense_Guide.txt", "An expense claim of Rs 80,000 needs the approval of the Finance Director.", "An expense claim of Rs 80,000 needs the approval of the HR manager."),
    ("Plant_Operations_Guide.txt", "The assembly point is at the east gate.", "The assembly point is at the canteen."),
    ("Plant_Operations_Guide.txt", "Compressed air leaks are repaired within 5 days.", "Compressed air leaks are repaired within 24 hours."),
    ("IT_Security_Policy.docx", "A password must be at least 14 characters long.", "A password must be at least 8 characters long."),
    ("Travel_Expense_Guide.txt", "The hotel limit in metro cities is Rs 7,500.", "The hotel limit in metro cities is Rs 4,500."),
]


class Judge:
    def __init__(self):
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(MODEL, device="cpu")

    def entails(self, passages, statement):
        """passages: [(title, text)]. Compares the statement with the closest sentences and their neighbours."""
        words = set(tokenize(statement))
        places = [(title, parts, i) for title, text in passages for parts in [split_sentences(text)] for i in range(len(parts))]
        places.sort(key=lambda place: -len(words & set(tokenize(place[1][place[2]]))))
        premises = [f"{title}. {' '.join(parts[max(0, i - a):i + b])}"
                    for title, parts, i in places[:3] for a, b in ((0, 1), (1, 1), (0, 2), (2, 2))]
        pairs = [(premise, statement) for premise in dict.fromkeys(premises)]
        scores = self.model.predict(pairs, apply_softmax=True, show_progress_bar=False)
        return bool(scores[:, ENTAILMENT].max() >= 0.5)

    def faithful(self, answer):
        """One verdict for each sentence that has a citation."""
        passages = {c["number"]: (title_of(c["filename"], c["location"]), c["context_text"]) for c in answer.citations}
        verdicts = []
        for sentence in checks.answer_sentences(answer.text.replace(REMOVED_PART, "")):
            numbers = checks.cited_numbers(sentence)
            if numbers:
                statement = checks.MARKER.sub("", sentence).replace("**", "").strip(" -*")
                verdicts.append(self.entails([passages[n] for n in numbers], statement))
        return verdicts


def title_of(filename, location=""):
    title = Path(filename).stem.replace("_", " ")
    return f"{title}: {location[9:]}" if location.startswith("Section: ") else title


def main():
    from rag.cleaning import clean_segments
    from rag.extraction import extract

    folder, judge = Path(__file__).parent, Judge()
    result = {"model": MODEL, "pairs": len(KNOWN), "true_accepted": 0, "false_rejected": 0}
    for filename, true, false in KNOWN:
        segments = clean_segments(extract(folder / "documents" / filename, filename.rsplit(".", 1)[1]).segments)
        passages = [(title_of(filename, f"Section: {s.section}" if s.section else ""), s.text) for s in segments]
        result["true_accepted"] += judge.entails(passages, true)
        result["false_rejected"] += not judge.entails(passages, false)
    (folder / "results").mkdir(exist_ok=True)
    (folder / "results" / "judge.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
