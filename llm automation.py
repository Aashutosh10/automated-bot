import argparse
import html
import json
import os
import sys

import pandas as pd


def load(path):
    df = pd.read_csv(path)
    if "date" not in df.columns:
        sys.exit("The CSV needs a 'date' column.")
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date")
    if len(df) < 2 or df.select_dtypes("number").empty:
        sys.exit("Need at least two rows and one numeric column.")
    return df


def summarise(df):
    """Compare the average of the later half with the earlier half."""
    half = len(df) // 2
    rows = []
    for col in df.select_dtypes("number").columns:
        before = df[col].iloc[:half].mean()
        after = df[col].iloc[-half:].mean()
        change = round((after - before) / before * 100, 1) if before else None
        rows.append({"metric": col, "earlier_avg": round(float(before), 1),
                     "later_avg": round(float(after), 1),
                     "change_pct": None if change is None or pd.isna(change) else float(change)})
    return rows


def ask_llm(rows):
    from openai import OpenAI, OpenAIError

    key = os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_MODEL")
    if not key or not model:
        sys.exit("Set OPENROUTER_API_KEY and OPENROUTER_MODEL first, or use --no-ai.")

    prompt = (
        "You are a web analyst. Use only the figures below. Do not invent numbers or causes. "
        'Reply with JSON only: {"findings": [three short strings], "action": "one suggested next step"}\n'
        + json.dumps(rows)
    )
    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key, timeout=60)
    try:
        response = client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}])
    except OpenAIError as error:
        sys.exit(f"OpenRouter request failed: {error}")
    return parse_reply(response.choices[0].message.content if response.choices else "")


def parse_reply(text):
    """Pick the JSON object out of the reply, even with extra text around it."""
    text = text or ""
    try:
        result = json.loads(text[text.index("{"):text.rindex("}") + 1])
        if isinstance(result["findings"], list) and isinstance(result["action"], str):
            return result
    except (ValueError, KeyError, TypeError):
        pass
    sys.exit("The model reply was not in the expected format. Run again or try another model.")


def build_html(df, rows, ai):
    e = lambda x: html.escape(str(x))
    table = "".join(
        f"<tr><td>{e(r['metric'])}</td><td>{r['earlier_avg']:,}</td><td>{r['later_avg']:,}</td>"
        f"<td>{'n/a' if r['change_pct'] is None else format(r['change_pct'], '+.1f') + '%'}</td></tr>"
        for r in rows)
    text = ""
    if ai:
        items = "".join(f"<li>{e(f)}</li>" for f in ai["findings"])
        text = (f"<h2>Key findings (AI-generated, please check)</h2><ul>{items}</ul>"
                f"<h2>Suggested action</h2><p>{e(ai['action'])}</p>")
    return f"""<!doctype html><meta charset="utf-8"><title>Analytics report</title>
<style>body{{font-family:Arial,sans-serif;max-width:720px;margin:40px auto;padding:0 16px;color:#000}}
table{{border-collapse:collapse;width:100%}}th,td{{border-bottom:1px solid #999;padding:8px;text-align:right}}
th:first-child,td:first-child{{text-align:left}}</style>
<h1>Analytics report</h1>
<p>{df['date'].min():%d.%m.%Y} to {df['date'].max():%d.%m.%Y}, {len(df)} rows</p>
<h2>Average per row: earlier half vs later half</h2>
<table><tr><th>Metric</th><th>Earlier</th><th>Later</th><th>Change</th></tr>{table}</table>
{text}"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--out", default="report.html")
    parser.add_argument("--no-ai", action="store_true")
    args = parser.parse_args()

    df = load(args.csv)
    rows = summarise(df)
    ai = None if args.no_ai else ask_llm(rows)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(build_html(df, rows, ai))
    print(f"Report saved to {args.out}")


if __name__ == "__main__":
    main()