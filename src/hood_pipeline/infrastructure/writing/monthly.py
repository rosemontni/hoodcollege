"""Monthly features and a bounded, optional CPU sentence selector."""
from collections import Counter
import logging
import os
from pathlib import Path
import re

from hood_pipeline.domain.models import FetchedArticle

log = logging.getLogger(__name__)


def _sentences(article: FetchedArticle) -> list[str]:
    choices = []
    body = article.body[:8000]
    if article.source_id.startswith("hood_athletics"):
        # Player links and hometowns often break the opening sentence into several lines.
        body = re.sub(r"\n(?=[A-Z][^\n]{1,45}\n\(|\(|[a-z])", " ", body)
    for line in body.splitlines():
        line = " ".join(line.split())
        # Protect initials and common abbreviations while splitting prose.
        protected = re.sub(r"\b([A-Z]|Dr|Prof|Md|Mr|Mrs|Ms|Jr|Sr)\.", r"\1∯", line)
        for part in re.split(r"(?<=[.!?]) +(?=[A-Z])", protected):
            sentence = part.replace("∯", ".")
            if not (55 <= len(sentence) <= 290 and sentence.endswith(".") and sentence[0].isupper()):
                continue
            if re.search(r"https?://|@|[\[\]]|skip to|click here|learn more|all rights reserved|"
                         r"^(He|She|It|They|This|These|Those|That|His|Her|Their|We|I|You|In addition|For more|"
                         r"How it happened|Inside the box|Additional|Come explore|In the conversation|"
                         r"On one hand|In total|Across all|But|Meanwhile)\b",
                         sentence, re.I):
                continue
            if (sentence != article.title and sentence not in choices
                    and sentence.count("“") == sentence.count("”")):
                choices.append(sentence)
    terms = _keywords(article.title)

    def score(sentence):
        overlap = len(terms.intersection(re.findall(r"\w+", sentence.casefold())))
        money = 4 if "$" in article.title or "grant" in terms else 1
        return (money * ("$" in sentence) + 2 * min(4, overlap)
                + 2 * bool(re.search(r"\d", sentence)) + ("Hood" in sentence))
    return sorted(choices, key=score, reverse=True)[:5]


def _selector(path: str):
    from llama_cpp import Llama, LlamaGrammar

    model = Llama(model_path=path, n_ctx=1024, n_threads=2, n_threads_batch=2,
                  n_gpu_layers=0, verbose=False, seed=42)

    def vote(title, lead, choices):
        labels = "ABCDE"[:len(choices)]
        options = "\n".join(f"{key}. {value}" for key, value in zip(labels, choices))
        prompt = (
            "<|im_start|>system\nYou are a newspaper editor.<|im_end|>\n"
            f"<|im_start|>user\nHeadline: {title[:160]}\nLead: {lead}\n{options}\n"
            "Which sentence adds a useful detail to the lead? "
            "Pick a specific result. Answer with one letter.<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        grammar = LlamaGrammar.from_string(f"root ::= [{labels}]", verbose=False)
        answer = model(prompt, grammar=grammar, max_tokens=1, temperature=0)
        label = answer["choices"][0]["text"].strip()
        if len(label) != 1 or label not in labels:
            raise ValueError("Invalid sentence label")
        return labels.index(label)

    def choose(title, lead, choices):
        # Rotate the options so choosing a fixed letter gives no advantage.
        votes = Counter()
        for shift in range(len(choices)):
            rotated = choices[shift:] + choices[:shift]
            votes[(vote(title, lead, rotated) + shift) % len(choices)] += 1
        # Prefer the higher-ranked sentence when votes tie.
        return max(range(len(choices)), key=lambda i: votes[i])

    return choose


def _keywords(text):
    return set(re.findall(r"\w{4,}", text.casefold())) - {
        "hood", "college", "students", "student", "from", "with", "that", "2026",
    }


def _overlap(left, right):
    shorter = min(len(left), len(right))
    if shorter < 2:
        return bool(left) and left == right
    return len(left & right) >= 0.75 * shorter


def _highlights(articles):
    buckets = {}
    titles = set()
    for article in articles:
        key = re.sub(r"\W+", " ", article.title.casefold()).strip()
        if not key or key in titles:
            continue
        titles.add(key)
        source = article.source_id
        group = ("sports" if source.startswith("hood_athletics") else
                 source if source in {"hood_news", "hood_stories"} else "local")
        choices = _sentences(article)
        if group == "local":
            choices = [s for s in choices if re.search(r"\bHood\b", s)]
            if not choices and "hood" not in key:
                continue
        priority = int(bool(re.search(
            r"\b(grants?|awards?|record|wins?|launch|opens?|partnership|students?|receives)\b", key
        )))
        if "spotlight" in key:
            priority = 0
        if article.title.endswith("?") or "right for you" in key:
            priority = -1
        buckets.setdefault(group, []).append((article, choices, priority))
    for rows in buckets.values():
        rows.sort(key=lambda row: (bool(row[1]), row[2], len(row[1])), reverse=True)
    seen = []
    for i in range(2):
        for group in ("hood_news", "hood_stories", "local", "sports"):
            rows = buckets.get(group, [])
            if i and group in {"local", "sports"}:
                continue
            for article, choices, _ in rows:
                terms = _keywords(article.title)
                if "spotlight" in terms:
                    terms = {"spotlight"}
                if any(article.url == url or _overlap(terms, prev) for url, prev in seen):
                    continue
                seen.append((article.url, terms))
                yield article, choices
                break


def briefs(articles: list[FetchedArticle], model_path: str = "") -> str:
    lines = []
    choose = None
    highlights = list(_highlights(articles))
    if model_path and any(len(options) > 2 for _, options in highlights):
        try:
            choose = _selector(model_path)
        except Exception:
            log.warning("Using default excerpts because the monthly model failed to load", exc_info=True)
    for article, choices in highlights:
        sentence = choices[0] if choices else ""
        lead_terms = _keywords(sentence)
        details = [s for s in choices[1:] if len(_keywords(s) - lead_terms) >= 4
                   and not re.match(r"^(But|That|Additionally|However|For example|Meanwhile)\b", s)]
        excerpts = [sentence] if sentence else []
        if choose and len(details) > 1:
            try:
                index = choose(article.title, sentence, details)
                excerpts.append(details[index])
            except Exception:
                log.warning("Using default excerpts after a model error", exc_info=True)
                choose = None
        lines.extend([f"### {article.title}", ""])
        for excerpt in excerpts:
            lines.extend([f"“{excerpt}”", ""])
        lines.extend([f"[Read the story]({article.url})", ""])
    return "\n".join(lines).strip()


def feature(month: str, articles: list[FetchedArticle]) -> str:
    edition = Path(__file__).with_name("editions") / f"{month}.md"
    if edition.exists():
        text = edition.read_text(encoding="utf-8").strip()
        links = set(re.findall(r"\]\((https?://[^)]+)\)", text))
        if links and links <= {a.url for a in articles}:
            return text.removeprefix("# ")
    digest = briefs(articles, os.getenv("HOOD_MONTHLY_MODEL", ""))
    if digest:
        return "Hood College in the news · Selected excerpts\n\n" + digest
    return "Hood College in the news\n\nNo dated stories were available for highlights this month."
