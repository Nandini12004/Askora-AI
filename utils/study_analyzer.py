import ast
import re
from collections import Counter, defaultdict


_STOP_WORDS = {
    "about", "after", "again", "also", "am", "among", "an", "and", "any",
    "are", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "could", "did", "do", "does",
    "during", "each", "for", "from", "further", "had", "has", "have",
    "having", "he", "her", "here", "hers", "him", "his", "how", "i", "if",
    "in", "into", "is", "it", "its", "may", "might", "more", "most", "must",
    "no", "nor", "not", "of", "off", "on", "once", "one", "only", "or",
    "other", "our", "out", "over", "own", "same", "she", "should", "so",
    "some", "such", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where",
    "which", "while", "who", "whom", "why", "will", "with", "would", "you",
    "your", "using", "used", "use", "important", "example", "examples",
    "figure", "table", "chapter", "section", "page", "note", "notes",
}
_TOKEN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,}")
_SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+|\n+")
_DEFINITION_PATTERN = re.compile(
    r"\b(?:is defined as|are defined as|refers to|is called|means)\b",
    re.IGNORECASE,
)
_FORMULA_PATTERN = re.compile(
    r"(?:\b[A-Za-z][A-Za-z0-9_]*\s*=\s*[^.;,\n]{1,60}"
    r"|(?:\b[A-Za-z0-9]+\s*[+\-*/^=]\s*[A-Za-z0-9(]))"
)
_COMPARISON_PATTERN = re.compile(
    r"\b(?:whereas|in contrast|compared with|compared to|"
    r"difference between|similarities between|versus|vs\.?)\b",
    re.IGNORECASE,
)
_BULLET_PATTERN = re.compile(r"^(?:[-*•▪◦]|\d+[.)])\s+")
_HEADING_PATTERN = re.compile(
    r"^(?:chapter|unit|section|module)\s+[\w.-]+|^\d+(?:\.\d+)*\s+\S",
    re.IGNORECASE,
)
_PROGRAM_PATTERNS = {
    "Python": (
        re.compile(r"^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\("),
        re.compile(r"^\s*class\s+[A-Za-z_]\w*(?:\([^)]*\))?\s*:"),
        re.compile(r"^\s*(?:from\s+\S+\s+import|import\s+\S+)"),
        re.compile(r"^\s*for\s+.+\s+in\s+.+:\s*(?:#.*)?$"),
        re.compile(r"^\s*(?:if|elif|while)\s+.+:\s*(?:#.*)?$"),
        re.compile(r"^\s*(?:else|try|finally)\s*:\s*(?:#.*)?$"),
        re.compile(r"^\s*(?:except\b.*|with\b.+:\s*)$"),
        re.compile(r"^\s*(?:return\b|print\s*\(|raise\b|pass\s*$|break\s*$|continue\s*$)"),
    ),
    "Java": (
        re.compile(r"^\s*(?:public|private|protected)\s+class\s+\w+"),
        re.compile(
            r"^\s*(?:public|private|protected)\s+(?:static\s+)?"
            r"(?:void|int|double|float|long|short|byte|char|boolean|String|\w+)"
            r"\s+\w+\s*\("
        ),
        re.compile(r"^\s*System\.out\.(?:print|println)\s*\("),
        re.compile(
            r"^\s*(?:int|double|float|long|short|byte|char|boolean|String|var)"
            r"\s+\w+\s*="
        ),
        re.compile(r"^\s*(?:for|while|if)\s*\("),
    ),
    "C++": (
        re.compile(r"^\s*#\s*include\s*[<\"]"),
        re.compile(r"^\s*using\s+namespace\s+std\s*;"),
        re.compile(r"^\s*(?:int|auto)\s+main\s*\("),
        re.compile(r"^\s*(?:std::)?(?:cout|cin)\s*(?:<<|>>)"),
        re.compile(r"^\s*(?:int|double|float|long|short|char|bool|auto)\s+\w+\s*="),
        re.compile(r"^\s*(?:for|while|if)\s*\("),
    ),
    "JavaScript": (
        re.compile(r"^\s*function\s+[A-Za-z_$][\w$]*\s*\("),
        re.compile(r"^\s*(?:const|let|var)\s+[\w$]+\s*="),
        re.compile(r"^\s*console\.(?:log|error|warn)\s*\("),
        re.compile(r"^\s*(?:async\s+)?(?:\([^)]*\)|[\w$]+)\s*=>"),
        re.compile(r"^\s*(?:for|while|if)\s*\("),
    ),
    "SQL": (
        re.compile(
            r"^\s*(?:SELECT\b.*(?:\bFROM\b|;|\*)|WITH\b.+\bAS\s*\()",
            re.IGNORECASE,
        ),
        re.compile(r"^\s*INSERT\s+INTO\b", re.IGNORECASE),
        re.compile(r"^\s*UPDATE\s+\w+\s+SET\b", re.IGNORECASE),
        re.compile(r"^\s*DELETE\s+FROM\b", re.IGNORECASE),
        re.compile(r"^\s*(?:CREATE|ALTER|DROP)\s+(?:TABLE|INDEX|VIEW)\b", re.IGNORECASE),
    ),
    "Pseudocode": (
        re.compile(r"^\s*(?:BEGIN|END|INPUT|OUTPUT|READ|WRITE)\b", re.IGNORECASE),
        re.compile(r"^\s*WHILE\s+.+\s+DO\s*$", re.IGNORECASE),
        re.compile(r"^\s*FOR\s+.+\s+DO\s*$", re.IGNORECASE),
        re.compile(r"^\s*IF\s+.+\s+THEN\s*$", re.IGNORECASE),
        re.compile(r"^\s*(?:SET|RETURN)\s+\w+", re.IGNORECASE),
    ),
}
_CODE_ASSIGNMENT_PATTERN = re.compile(
    r"^\s*[A-Za-z_$][\w.$]*(?:\[[^\]]+\])?\s*"
    r"(?:\+=|-=|\*=|/=|%=|=(?!=))\s*.+;?\s*$"
)
_CODE_CALL_PATTERN = re.compile(
    r"^\s*(?:return\s+)?[A-Za-z_$][\w.$]*\s*\([^;]*\)\s*;?\s*$"
)
_CODE_STRUCTURE_PATTERN = re.compile(r"^\s*[{}()[\],;]+\s*$")
_FUNCTION_NAME_PATTERN = re.compile(
    r"\b(?:def|function)\s+([A-Za-z_$][\w$]*)\s*\("
    r"|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
    r"(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)"
    r"|(?:public|private|protected)?\s*(?:static\s+)?"
    r"(?:void|int|double|float|long|short|byte|char|boolean|String|auto)"
    r"\s+([A-Za-z_$][\w$]*)\s*\("
)


def _is_heading(line: str) -> bool:
    words = line.split()
    if not words or len(words) > 12:
        return False
    return bool(
        _HEADING_PATTERN.search(line.strip())
        or (len(words) > 1 and line.isupper())
        or (
            len(words) > 1
            and line.istitle()
            and not line.rstrip().endswith((".", "?", "!"))
        )
    )


def _program_page_analysis(text: str) -> dict | None:
    lines = text.splitlines()
    matches_by_language = {
        language: set()
        for language in _PROGRAM_PATTERNS
    }
    for index, line in enumerate(lines):
        for language, patterns in _PROGRAM_PATTERNS.items():
            if any(pattern.search(line) for pattern in patterns):
                matches_by_language[language].add(index)

    select_match = re.search(
        r"(?is)^\s*SELECT\b.{0,600}?\bFROM\s+[A-Za-z_][\w.]*",
        text,
    )
    if select_match:
        lines_before_from = text[:select_match.end()].splitlines()
        from_line = len(lines_before_from) - 1
        select_line = next(
            (
                index
                for index, line in enumerate(lines)
                if re.match(r"^\s*SELECT\b", line, re.IGNORECASE)
            ),
            None,
        )
        if select_line is not None:
            matches_by_language["SQL"].update(
                range(select_line, min(from_line, len(lines) - 1) + 1)
            )
            for index, line in enumerate(lines):
                if re.match(
                    r"^\s*(?:WHERE|JOIN|GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT)\b",
                    line,
                    re.IGNORECASE,
                ):
                    matches_by_language["SQL"].add(index)

    detected_languages = [
        (len(indexes), language)
        for language, indexes in matches_by_language.items()
        if indexes
    ]
    if not detected_languages:
        return None
    detected_languages.sort(
        key=lambda item: (-item[0], list(_PROGRAM_PATTERNS).index(item[1]))
    )
    _, language = detected_languages[0]
    code_lines = set(matches_by_language[language])

    for index, line in enumerate(lines):
        if (
            _CODE_ASSIGNMENT_PATTERN.match(line)
            or _CODE_CALL_PATTERN.match(line)
            or _CODE_STRUCTURE_PATTERN.match(line)
        ):
            code_lines.add(index)

    code_text = "\n".join(
        line if index in code_lines else ""
        for index, line in enumerate(lines)
    ).strip()
    malformed = False
    if language == "Python":
        try:
            ast.parse(code_text)
        except SyntaxError:
            malformed = True
    elif language != "SQL" and language != "Pseudocode":
        for opening, closing in (("(", ")"), ("{", "}"), ("[", "]")):
            if code_text.count(opening) != code_text.count(closing):
                malformed = True
                break
    elif language == "SQL":
        if re.search(r"\bSELECT\b", code_text, re.IGNORECASE):
            has_from_table = re.search(
                r"\bFROM\s+[A-Za-z_][\w.]*",
                code_text,
                re.IGNORECASE,
            )
            has_literal_select = re.search(
                r"\bSELECT\s+(?:\d+|['\"][^'\"]*['\"])\s*;?\s*$",
                code_text,
                re.IGNORECASE,
            )
            malformed = not (has_from_table or has_literal_select)

    return {
        "language": language,
        "code_lines": code_lines,
        "code_text": code_text,
        "malformed": malformed,
    }


def _function_purpose(name: str, code_text: str) -> str:
    normalized_name = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).casefold()
    parts = set(normalized_name.split("_"))
    if "main" in parts:
        return "coordinates the program's main steps"
    if "best" in parts and ("move" in parts or "choice" in parts):
        if "board" in code_text.casefold():
            return "selects a candidate move using the board state"
        return "selects a preferred candidate"
    if "sort" in parts:
        return "orders a collection of values"
    if "search" in parts or "find" in parts:
        return "looks for a matching item or value"
    if "calculate" in parts or "compute" in parts:
        return "calculates a result"
    if "score" in parts or "evaluate" in parts:
        return "evaluates a score or state"
    return "has no reliably inferable purpose from the extracted snippet"


def _explain_program(program: dict) -> str | None:
    language = program["language"]
    code = program["code_text"]
    folded_code = code.casefold()
    if program["malformed"]:
        return None

    if language == "SQL":
        table_match = re.search(
            r"\bFROM\s+([A-Za-z_][\w.]*)",
            code,
            re.IGNORECASE,
        )
        if re.search(r"\bSELECT\b", code, re.IGNORECASE):
            if table_match:
                explanation = (
                    f"This SQL query retrieves rows from `{table_match.group(1)}`"
                )
            else:
                explanation = "This SQL statement returns a selected literal value"
            if re.search(r"\bWHERE\b", code, re.IGNORECASE):
                explanation += " and filters them using a condition"
            if re.search(r"\bJOIN\b", code, re.IGNORECASE):
                explanation += " by combining related tables"
            if re.search(r"\bGROUP\s+BY\b", code, re.IGNORECASE):
                explanation += " into groups"
            if re.search(r"\bORDER\s+BY\b", code, re.IGNORECASE):
                explanation += " in a chosen order"
            return explanation + "."
        operation = re.search(
            r"^\s*(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b",
            code,
            re.IGNORECASE,
        )
        if operation:
            descriptions = {
                "insert": "adds rows to a table",
                "update": "changes values in matching rows",
                "delete": "removes matching rows",
                "create": "defines a database object",
                "alter": "changes a database object's structure",
                "drop": "removes a database object",
            }
            return (
                "This SQL statement "
                + descriptions[operation.group(1).casefold()]
                + "."
            )
        return None

    if language == "Pseudocode":
        if re.search(r"\b(?:WHILE|FOR)\b", code, re.IGNORECASE):
            return (
                "This pseudocode describes a repeated algorithmic process. "
                "Its exact result is not clear from the extracted steps."
            )
        if re.search(r"\b(?:INPUT|READ)\b", code, re.IGNORECASE) and re.search(
            r"\b(?:OUTPUT|WRITE)\b",
            code,
            re.IGNORECASE,
        ):
            return "This pseudocode reads input, processes it, and produces output."
        return None

    if language == "Python":
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return None
        functions = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        loops = sum(
            isinstance(node, (ast.For, ast.AsyncFor, ast.While))
            for node in ast.walk(tree)
        )
        conditions = sum(
            isinstance(node, ast.If)
            for node in ast.walk(tree)
        )
    else:
        functions = [
            name
            for match in _FUNCTION_NAME_PATTERN.finditer(code)
            for name in match.groups()
            if name
        ]
        loops = len(
            re.findall(r"\b(?:for|while)\s*\(", code, re.IGNORECASE)
        )
        conditions = len(re.findall(r"\bif\s*\(", code, re.IGNORECASE))

    if re.search(r"\b(?:minimax|mini_max|alpha_beta)\b", folded_code):
        explanation = (
            "The algorithm searches possible game outcomes to choose a strong move."
        )
    elif re.search(r"\bbinary[_ ]?search\b", folded_code):
        explanation = (
            "The algorithm narrows a sorted search range to locate a target value."
        )
    elif re.search(r"\b(?:bubble|merge|quick)[_ ]?sort\b", folded_code):
        explanation = "The algorithm arranges values into sorted order."
    elif functions and any(
        re.search(r"\b(?:best_move|choose_move|select_move)\b", name, re.I)
        for name in functions
    ):
        explanation = (
            "The code examines candidate moves and returns a preferred move."
        )
    elif loops and conditions:
        explanation = (
            "The code repeats steps over values and uses conditions to decide "
            "which results or actions to keep."
        )
    elif loops:
        explanation = "The code repeats an operation over values or until a condition changes."
    elif conditions:
        explanation = "The code uses conditional branches to choose which action to take."
    elif re.search(r"\b(?:print|println|console\.log|cout)\b", code):
        explanation = "The code sends a result or message to standard output."
    else:
        explanation = None

    if functions:
        function_details = [
            f"`{name}` {_function_purpose(name, folded_code)}"
            for name in dict.fromkeys(functions)
        ]
        explanation = (
            (explanation + " " if explanation else "")
            + "Function purpose: "
            + "; ".join(function_details)
            + "."
        )
    if explanation is None:
        return None

    concepts = []
    if loops:
        concepts.append("loops")
    if conditions:
        concepts.append("conditional branching")
    if re.search(r"\breturn\b", code):
        concepts.append("returning a result")
    if concepts:
        explanation += " Key concepts: " + ", ".join(concepts) + "."
    return f"{language} code explanation: {explanation}"


def _sentence_records(document: dict) -> tuple[list[dict], list[dict]]:
    records = []
    headings = []
    for page in document.get("pages", []):
        page_number = page.get("page_number")
        source_label = page.get(
            "source_label",
            document.get("source_label", "Page"),
        )
        recognition_status = page.get("recognition_status", "direct_text")
        program = _program_page_analysis(page.get("text", ""))
        code_lines = program["code_lines"] if program else set()
        line_buffer = []
        current_heading = None

        def flush_lines(is_heading: bool = False) -> None:
            if not line_buffer:
                return
            joined_text = " ".join(line_buffer)
            line_buffer.clear()
            for sentence in _SENTENCE_PATTERN.split(joined_text):
                sentence = sentence.strip(" -•\t")
                if len(sentence.split()) < 4:
                    continue
                records.append(
                    {
                        "text": sentence,
                        "page_number": page_number,
                        "source_label": source_label,
                        "recognition_status": recognition_status,
                        "is_heading": is_heading,
                        "section_title": current_heading,
                    }
                )

        for line_index, raw_line in enumerate(page.get("text", "").splitlines()):
            if line_index in code_lines:
                flush_lines()
                continue
            line = " ".join(raw_line.split()).strip()
            if not line:
                flush_lines()
                continue
            if _is_heading(line):
                flush_lines()
                current_heading = line
                headings.append(
                    {
                        "text": line,
                        "page_number": page_number,
                        "source_label": source_label,
                    }
                )
                line_buffer.append(line)
                flush_lines(is_heading=True)
                continue
            if current_heading and line.casefold().startswith(
                current_heading.casefold()
            ):
                remainder = line[len(current_heading):].lstrip()
                if (
                    len(remainder.split()) >= 4
                    and remainder
                    and remainder[0].isupper()
                ):
                    line = remainder
            bullet_match = _BULLET_PATTERN.match(line)
            if bullet_match:
                flush_lines()
                line = line[bullet_match.end():]
            line_buffer.append(line)
        flush_lines()
    return records, headings


def _topic_data(records: list[dict]) -> list[dict]:
    occurrences = Counter()
    page_numbers = defaultdict(set)
    heading_counts = Counter()
    definition_counts = Counter()

    for record in records:
        text = record["text"].lower()
        tokens = [token.lower() for token in _TOKEN_PATTERN.findall(text)]
        candidates = set()
        candidates.update(
            token for token in tokens if token not in _STOP_WORDS
        )
        candidates.update(
            f"{first} {second}"
            for first, second in zip(tokens, tokens[1:])
            if first not in _STOP_WORDS and second not in _STOP_WORDS
        )
        for candidate in candidates:
            occurrences[candidate] += text.count(candidate)
            page_numbers[candidate].add(record["page_number"])
            if _is_heading(record["text"]):
                heading_counts[candidate] += 1
            if _DEFINITION_PATTERN.search(record["text"]):
                definition_counts[candidate] += 1

    ranked = []
    for topic, count in occurrences.items():
        pages = sorted(page for page in page_numbers[topic] if page is not None)
        spread = len(pages)
        heading_hits = heading_counts[topic]
        definition_hits = definition_counts[topic]
        if (
            len(records) > 8
            and count < 2
            and spread < 2
            and not heading_hits
            and not definition_hits
        ):
            continue
        score = count + (2 * spread) + (3 * heading_hits) + definition_hits
        ranked.append(
            {
                "topic": topic,
                "page_numbers": pages,
                "score": score,
                "evidence": [
                    description
                    for present, description in (
                        (count > 1, f"repeats {count} times"),
                        (spread > 1, f"appears on {spread} pages"),
                        (heading_hits > 0, "appears in a heading"),
                        (definition_hits > 0, "appears in a definition"),
                    )
                    if present
                ],
            }
        )

    ranked.sort(
        key=lambda item: (
            -item["score"],
            -len(item["topic"].split()),
            item["topic"],
        )
    )
    if not ranked:
        return []

    highest_score = ranked[0]["score"]
    for topic in ranked[:8]:
        ratio = topic["score"] / highest_score
        topic["priority"] = (
            "High" if ratio >= 0.7 else "Medium" if ratio >= 0.4 else "Low"
        )
    return ranked[:8]


def _summarize_pages(document: dict) -> list[dict]:
    records, _ = _sentence_records(document)
    records_by_page = defaultdict(list)
    for record in records:
        if not record["is_heading"]:
            records_by_page[record["page_number"]].append(record["text"])

    summaries = []
    for page in document.get("pages", []):
        page_number = page.get("page_number")
        text = page.get("text", "").strip()
        status = page.get("recognition_status", "direct_text")
        program = _program_page_analysis(text)
        tokens = [
            token.lower()
            for token in _TOKEN_PATTERN.findall(text)
            if token.lower() not in _STOP_WORDS
        ]
        counts = Counter(tokens)
        keywords = [
            term for term, _ in counts.most_common(5)
        ]
        summary = None
        status_message = None

        if status in {"blank", "unreadable"} or not text:
            status_message = (
                "No readable text was recognized on this page."
                if status != "blank"
                else "This page appears blank or contains no extractable text."
            )
        elif program:
            sentences = records_by_page.get(page_number, [])
            theory_summary = _select_summary_text(sentences, counts)
            code_summary = _explain_program(program)
            if code_summary:
                summary = (
                    f"Theory: {theory_summary}\n\n{code_summary}"
                    if theory_summary
                    else code_summary
                )
            elif theory_summary:
                summary = (
                    f"Theory: {theory_summary}\n\n"
                    f"Code explanation: The extracted {program['language']} "
                    "snippet is incomplete or lacks enough context for a "
                    "reliable explanation. Raw source code is omitted."
                )
            else:
                status_message = (
                    f"This page contains {program['language']} code, but the "
                    "extracted snippet is incomplete or lacks enough context "
                    "for a reliable explanation. Raw source code is hidden."
                )
        elif len(tokens) < 8:
            status_message = (
                "Only a small amount of text was recognized; there is not "
                "enough evidence for a reliable summary."
            )
        else:
            summary = _select_summary_text(
                records_by_page.get(page_number, []),
                counts,
            ) or text

        summaries.append(
            {
                "page_number": page_number,
                "source_label": page.get(
                    "source_label",
                    document.get("source_label", "Page"),
                ),
                "recognition_status": status,
                "summary": summary,
                "status_message": status_message,
                "keywords": keywords,
            }
        )
    return summaries


def _select_summary_text(sentences: list[str], counts: Counter) -> str:
    if not sentences:
        return ""
    ranked_sentences = sorted(
        sentences,
        key=lambda sentence: (
            -sum(
                counts[token.lower()]
                for token in _TOKEN_PATTERN.findall(sentence)
                if token.lower() not in _STOP_WORDS
            ),
            -len(sentence.split()),
        ),
    )
    selected_sentences = []
    selected_text = set()
    total_words = 0
    for sentence in ranked_sentences:
        normalized = sentence.casefold()
        word_count = len(sentence.split())
        if normalized in selected_text:
            continue
        if selected_sentences and total_words + word_count > 90:
            continue
        selected_sentences.append(sentence)
        selected_text.add(normalized)
        total_words += word_count
        if len(selected_sentences) == 3:
            break
    return " ".join(
        sentence
        for sentence in sentences
        if sentence.casefold() in selected_text
    )


def _topic_summaries(records: list[dict], topics: list[dict]) -> list[dict]:
    summaries = []
    selected_terms = []
    seen_headings = set()

    for heading in (record for record in records if record["is_heading"]):
        heading_text = heading["text"].strip()
        heading_key = (heading["page_number"], heading_text.casefold())
        if heading_key in seen_headings:
            continue
        seen_headings.add(heading_key)
        display_topic = re.sub(
            r"^(?:chapter|unit|section|module)\s+[\w.-]+\s+",
            "",
            heading_text,
            flags=re.IGNORECASE,
        ).strip() or heading_text
        candidates = [
            record
            for record in records
            if not record["is_heading"]
            and record["page_number"] == heading["page_number"]
            and (record.get("section_title") or "").casefold()
            == heading_text.casefold()
            and len(record["text"].split()) >= 6
        ]
        if display_topic != heading_text:
            topic_terms = {
                token.casefold()
                for token in _TOKEN_PATTERN.findall(display_topic)
                if token.casefold() not in _STOP_WORDS
            }
            candidates.extend(
                record
                for record in records
                if not record["is_heading"]
                and record["page_number"] != heading["page_number"]
                and topic_terms.issubset(
                    {
                        token.casefold()
                        for token in _TOKEN_PATTERN.findall(record["text"])
                    }
                )
                and len(record["text"].split()) >= 6
            )
        points = []
        seen_text = set()
        for record in candidates:
            normalized = record["text"].casefold()
            if normalized in seen_text:
                continue
            seen_text.add(normalized)
            points.append(record)
            if len(points) == 4:
                break
        if not points:
            continue

        terms = {
            token.casefold()
            for token in _TOKEN_PATTERN.findall(display_topic)
            if token.casefold() not in _STOP_WORDS
        }
        if not terms or any(terms.issubset(existing) for existing in selected_terms):
            continue
        selected_terms.append(terms)
        matching_topics = [
            topic
            for topic in topics
            if topic["topic"].casefold() in display_topic.casefold()
            or set(topic["topic"].casefold().split()).issubset(terms)
        ]
        matching_topics.sort(key=lambda topic: -topic["score"])
        summaries.append(
            {
                "topic": display_topic.title(),
                "priority": (
                    matching_topics[0]["priority"] if matching_topics else "Medium"
                ),
                "page_numbers": sorted(
                    {
                        point["page_number"]
                        for point in points
                        if point["page_number"] is not None
                    }
                ),
                "points": points,
            }
        )
        if len(summaries) == 20:
            return summaries

    for topic in topics:
        terms = topic["topic"].casefold().split()
        term_set = set(terms)
        if any(term_set.issubset(existing) for existing in selected_terms):
            continue

        candidates = []
        for record in records:
            if record["is_heading"] or len(record["text"].split()) < 6:
                continue
            text = record["text"]
            folded_text = text.casefold()
            matched_terms = {
                term
                for term in terms
                if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded_text)
            }
            if not matched_terms:
                continue
            if len(terms) > 1 and len(matched_terms) < 2:
                continue
            relevance = len(matched_terms) / len(term_set)
            if " ".join(terms) in folded_text:
                relevance += 1
            candidates.append((relevance, record))

        candidates.sort(
            key=lambda item: (
                -item[0],
                item[1]["page_number"] or 0,
                item[1]["text"].casefold(),
            )
        )
        points = []
        seen_text = set()
        for _, record in candidates:
            normalized = record["text"].casefold()
            if normalized in seen_text:
                continue
            seen_text.add(normalized)
            points.append(record)
            if len(points) == 4:
                break
        if not points:
            continue

        selected_terms.append(term_set)
        summaries.append(
            {
                "topic": topic["topic"].title(),
                "priority": topic["priority"],
                "page_numbers": sorted(
                    {
                        point["page_number"]
                        for point in points
                        if point["page_number"] is not None
                    }
                ),
                "points": points,
            }
        )
        if len(summaries) == 20:
            break
    return summaries


def analyze_document(document: dict) -> dict:
    """Build a local, evidence-linked study overview from extracted document text."""
    pages = document.get("pages", [])
    readable_pages = [
        page for page in pages if page.get("text", "").strip()
    ]
    records, headings = _sentence_records(document)
    topics = _topic_data(records)

    topic_weights = {
        topic["topic"]: topic["score"] for topic in topics
    }
    summary_candidates = []
    for record in records:
        if record["is_heading"]:
            continue
        sentence = record["text"].casefold()
        score = sum(
            weight
            for topic, weight in topic_weights.items()
            if re.search(rf"(?<!\w){re.escape(topic)}(?!\w)", sentence)
        )
        if score:
            summary_candidates.append((score, record))
    summary_candidates.sort(
        key=lambda item: (-item[0], item[1]["page_number"] or 0)
    )
    summary = []
    seen_sentences = set()
    summarized_pages = set()
    for _, record in summary_candidates:
        normalized = record["text"].casefold()
        page_number = record["page_number"]
        if normalized in seen_sentences or page_number in summarized_pages:
            continue
        seen_sentences.add(normalized)
        summarized_pages.add(page_number)
        summary.append(record)
        if len(summary) == 6:
            break
    if len(summary) < 6:
        for _, record in summary_candidates:
            normalized = record["text"].casefold()
            if normalized in seen_sentences:
                continue
            seen_sentences.add(normalized)
            summary.append(record)
            if len(summary) == 6:
                break

    definitions = [
        record
        for record in records
        if not record["is_heading"]
        and _DEFINITION_PATTERN.search(record["text"])
    ][:12]
    formulas = []
    comparisons = []
    for record in records:
        if record["is_heading"]:
            continue
        if _FORMULA_PATTERN.search(record["text"]):
            formulas.append(record)
        if _COMPARISON_PATTERN.search(record["text"]):
            comparisons.append(record)

    recognition_counts = Counter(
        page.get("recognition_status", "direct_text")
        for page in pages
    )
    source_label = document.get("source_label", "Page")

    return {
        "document_id": document.get("id"),
        "document_name": document.get("name", "Document"),
        "document_type": document.get("document_type", "digital"),
        "source_label": source_label,
        "total_pages": document.get("page_count", len(pages)),
        "readable_pages": len(readable_pages),
        "recognition_counts": dict(recognition_counts),
        "overview": summary,
        "page_summaries": _summarize_pages(document),
        "topic_summaries": _topic_summaries(records, topics),
        "headings": headings[:30],
        "topics": topics,
        "definitions": definitions,
        "formulas": formulas[:12],
        "comparisons": comparisons[:12],
    }
