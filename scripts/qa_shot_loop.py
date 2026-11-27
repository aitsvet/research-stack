#!/usr/bin/env python3
"""Test-style question card -> silent screenshot -> OCR -> retrieval -> answer.

Shows each question full screen as a multiple-choice test, waits for the frame
to settle, captures the screen with `screenshot_silent.py`, reads it with
tesseract, searches the corpus index, and asks a chat model to choose a variant
from the retrieved passages. One JSON line per question; loops the set.

    qa_shot_loop.py --questions qa_test.json --db .index/corpus.sqlite --loops 2

The question text used for retrieval is parsed back out of the OCR, not taken
from the input file; the input text is only a fallback when parsing fails.
"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(HERE, "corpus_index.py")
SILENT = os.path.join(HERE, "screenshot_silent.py")
LETTERS = {"А": "A", "Б": "B", "В": "C", "Г": "D"}


def capture(path):
    r = subprocess.run(["/usr/bin/python3", SILENT, path],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(path):
        raise RuntimeError(r.stderr.strip() or "silent screenshot failed")


def ocr(path):
    r = subprocess.run(["tesseract", path, "stdout", "-l", "rus+eng",
                        "--psm", "6"], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "tesseract failed")
    return r.stdout


def question_from_ocr(text):
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    start = None
    for i, ln in enumerate(lines):
        if "ВОПРОС" in ln.upper() and "ИЗ" in ln.upper():
            start = i + 1
            break
    if start is None:
        for i, ln in enumerate(lines):
            if ln.upper().startswith("ВОПРОС"):
                start = i + 1
                break
    if start is None:
        return None
    out = []
    for ln in lines[start:]:
        if re.match(r"^[АA][.)]\s", ln) or "ВЫБЕРИТЕ" in ln.upper():
            break
        out.append(ln)
    return " ".join(out).strip() or None


def search(question, args):
    r = subprocess.run(
        [sys.executable, INDEX, "search", question, "--db", args.db,
         "--primary", args.primary, "--support", str(args.support),
         "-k", str(args.k), "--json"],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "search failed")
    return json.loads(r.stdout)


def answer(ocr_text, hits, args):
    passages = "\n\n".join(
        f"[{i}] {h['path']}#p{h['page']} (index page {h['page']})\n"
        + re.sub(r"\n\s*\d{1,4}\s*$", "", h["text"])[:1000]
        for i, h in enumerate(hits, 1))
    prompt = (
        "Ты отвечаешь на тестовый вопрос только по приведённым отрывкам.\n"
        'Верни строго JSON: {"choice": "A"|"B"|"C"|"D"|null, '
        '"answer": "...", "citations": [номера страниц], '
        '"abstained": true|false}.\n'
        "Выбери один вариант, который подтверждается отрывками. Цитируй только "
        "страницы из списка. Номер страницы бери из заголовка отрывка (`#pN`), "
        "а не число, которое может стоять в конце текста: это печатная "
        "пагинация. Если отрывки не дают ответа, abstained=true, choice=null.\n\n"
        "Вопрос и варианты (распознанный текст с экрана):\n" + ocr_text +
        "\n\nОтрывки:\n" + passages)
    body = json.dumps({
        "model": args.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 400,
    }).encode()
    req = urllib.request.Request(
        args.endpoint.rstrip("/") + "/v1/chat/completions", body,
        {"Content-Type": "application/json",
         "Authorization": "Bearer " + args.key})
    with urllib.request.urlopen(req, timeout=args.timeout) as r:
        data = json.loads(r.read())
    content = data["choices"][0]["message"]["content"].strip()
    content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.M).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def letter(value):
    m = re.search(r"(?:ВАРИАНТ\s*)?([ABCDАБВГ])\b", str(value or "").upper())
    if not m:
        return ""
    ch = m.group(1)
    return LETTERS.get(ch, ch)


def citations(value, allowed):
    out = []
    for item in value or []:
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            pass
    return out


def show(root, question, number, total):
    import tkinter as tk
    for w in root.winfo_children():
        w.destroy()
    frame = tk.Frame(root, bg="white")
    frame.place(relx=0.5, y=40, anchor="n", width=1400)
    tk.Label(frame, text=f"ТЕСТ · ВОПРОС {number} ИЗ {total}",
             font=("DejaVu Sans", 10), fg="#666", bg="white",
             anchor="w").pack(fill="x")
    tk.Frame(frame, bg="#ddd", height=2).pack(fill="x", pady=(8, 18))
    tk.Label(frame, text=question["question"],
             font=("DejaVu Sans", 12, "bold"), fg="#111", bg="white",
             justify="left", anchor="w", wraplength=1280).pack(fill="x")
    tk.Label(frame, text="Выберите один вариант ответа.",
             font=("DejaVu Sans", 9), fg="#666", bg="white",
             anchor="w").pack(fill="x", pady=(6, 16))
    for key, text in question["variants"].items():
        row = tk.Frame(frame, bg="#f7f7f7", highlightbackground="#ccc",
                       highlightthickness=1)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=key, font=("DejaVu Sans", 11, "bold"),
                 bg="#f7f7f7", width=2, anchor="w").pack(
                     side="left", padx=(10, 4), pady=8)
        tk.Label(row, text=text, font=("DejaVu Sans", 10), bg="#f7f7f7",
                 justify="left", anchor="w", wraplength=1220).pack(
                     side="left", fill="x", expand=True, padx=(0, 10), pady=8)
    root.update_idletasks()
    root.update()


def blank(root):
    for w in root.winfo_children():
        w.destroy()
    root.update_idletasks()
    root.update()


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--primary", default="WIYS4IU6")
    ap.add_argument("--support", type=int, default=4)
    ap.add_argument("-k", type=int, default=10)
    ap.add_argument("--loops", type=int, default=1, help="0 = until interrupted")
    ap.add_argument("--settle", type=float, default=2.5)
    ap.add_argument("--gap", type=float, default=1.0)
    ap.add_argument("--model", default="gpt-6.2-sol")
    ap.add_argument("--endpoint", default="http://127.0.0.1:8317")
    ap.add_argument("--key-file", default="",
                    help="API key file; or set QA_API_KEY")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--log", default="qa_loop.jsonl")
    ap.add_argument("--shots", default=os.path.join(
        tempfile.gettempdir(), "qa_shots"))
    args = ap.parse_args(argv)

    args.key = os.environ.get("QA_API_KEY", "").strip()
    if not args.key:
        if not args.key_file:
            ap.error("pass --key-file or set QA_API_KEY")
        args.key = open(os.path.expanduser(args.key_file),
                        encoding="utf-8").read().strip()
    if not args.key:
        ap.error("empty API key")

    questions = json.load(open(args.questions, encoding="utf-8"))
    os.makedirs(args.shots, exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.log)), exist_ok=True)

    import tkinter as tk
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry("%dx%d+0+0" % (root.winfo_screenwidth(),
                                 root.winfo_screenheight()))
    root.attributes("-topmost", True)
    root.configure(bg="white")
    root.config(cursor="none")

    run = time.strftime("%Y%m%d-%H%M%S")
    loops = range(args.loops) if args.loops else iter(int, 1)
    ok_choice = ok_page = ok_both = total = 0
    try:
        for loop in loops:
            for number, q in enumerate(questions, 1):
                show(root, q, number, len(questions))
                time.sleep(args.settle)
                root.update()
                shot = os.path.join(
                    args.shots, f"{run}_l{loop + 1:02d}_{q['id']}.png")
                t0 = time.monotonic()
                try:
                    capture(shot)
                    text = ocr(shot)
                    query = question_from_ocr(text) or q["question"]
                    hits = search(query, args)
                    t1 = time.monotonic()
                    reply = answer(text, hits, args)
                except Exception as e:
                    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                              "run": run, "loop": loop + 1, "qid": q["id"],
                              "error": f"{type(e).__name__}: {e}"}
                    print(f"[{run} l{loop + 1} {q['id']}] ERROR {record['error']}")
                    with open(args.log, "a", encoding="utf-8") as f:
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                    total += 1
                    blank(root)
                    time.sleep(args.gap)
                    continue

                choice = letter(reply.get("choice"))
                cites = citations(reply.get("citations"), None)
                allowed = {h["page"] for h in hits}
                valid = [c for c in cites if c in allowed]
                yes_choice = choice == q["correct"]
                yes_page = q["page"] in valid
                total += 1
                ok_choice += yes_choice
                ok_page += yes_page
                ok_both += yes_choice and yes_page
                record = {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "run": run, "loop": loop + 1, "qid": q["id"],
                    "query": query, "ocr_ok": question_from_ocr(text) is not None,
                    "choice": choice, "correct": q["correct"],
                    "choice_ok": yes_choice,
                    "citations": cites, "valid_citations": valid,
                    "expected_page": q["page"], "page_ok": yes_page,
                    "abstained": bool(reply.get("abstained")),
                    "answer": reply.get("answer", ""),
                    "hits": [{"path": h["path"], "page": h["page"],
                              "score": h["score"]} for h in hits],
                    "seconds": round(t1 - t0, 2),
                    "shot": shot,
                }
                with open(args.log, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
                print(f"[{run} l{loop + 1} {q['id']}] "
                      f"choice={choice or '-'} expected={q['correct']} "
                      f"page={q['page']} cites={valid or '-'} "
                      f"ok={yes_choice and yes_page} {record['seconds']}s")
                blank(root)
                time.sleep(args.gap)
    except KeyboardInterrupt:
        pass
    finally:
        root.destroy()

    if total:
        print(f"summary: questions={total} choice_ok={ok_choice} "
              f"page_ok={ok_page} both={ok_both} log={args.log}")


if __name__ == "__main__":
    main(sys.argv[1:])
