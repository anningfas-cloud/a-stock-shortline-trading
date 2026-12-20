"""Evaluate a frozen shortline decision card. Research only; never places orders."""
import argparse
import json
from datetime import datetime
from pathlib import Path

REASONS = {"板块弱", "个股弱", "赔率不值", "硬风险"}

def ts(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("timestamps must include an offset")
    return result

def validate(card):
    if not card["id"] or not card["symbol"] or card["scope"] not in {"market", "entry", "position"}:
        raise ValueError("id, symbol and a valid scope required")
    keys = card["trigger"] + list(card["veto"])
    if not card["trigger"] or len(keys) != len(set(keys)) or not all(isinstance(k, str) and k.strip() for k in keys):
        raise ValueError("use a nonempty set of unique frozen condition ids")
    if not set(card["veto"].values()) <= REASONS:
        raise ValueError("invalid veto reason")
    if card["on_trigger"] not in {"market": {"方向升级", "方向降级"}, "entry": {"值得试错"}, "position": {"持有", "减仓", "退出"}}[card["scope"]]:
        raise ValueError("action must match the scope")
    if ts(card["published_at"]) >= ts(card["expires_at"]) or type(card["max_age_s"]) is not int or card["max_age_s"] <= 0:
        raise ValueError("invalid time window")

def decide(card, observation):
    validate(card)
    now = ts(observation["as_of"])
    def report(state, reason=None, **extra):
        return {"id": card["id"], "symbol": card["symbol"], "scope": card["scope"],
                "as_of": observation["as_of"], "state": state, "reason": reason, **extra}
    if now < ts(card["published_at"]):
        raise ValueError("cannot replay a card before publication")
    if now > ts(card["expires_at"]):
        return report("已到期")
    values = observation["conditions"]
    def read(key):
        if key not in values:
            return None
        row = values[key]
        if type(row["value"]) is not bool or not row.get("source"):
            return None
        event, available = ts(row["event_time"]), ts(row["available_at"])
        if not event <= available <= now or (now - event).total_seconds() > card["max_age_s"]:
            return None
        return row["value"]
    for key, reason in card["veto"].items():
        if read(key) is True:
            return report("已失效", reason, condition=key)
    missed = [key for key in card["trigger"] if read(key) is False]
    unknown = [key for key in card["trigger"] + list(card["veto"]) if read(key) is None]
    if missed:
        return report("未触发", unmet=missed, missing=unknown)
    if unknown:
        return report("无法确认", "数据不足", missing=unknown)
    return report("已触发", action=card["on_trigger"])

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "check"))
    parser.add_argument("card")
    parser.add_argument("input", help="plan draft for freeze or timestamped observations for check")
    args = parser.parse_args()
    if args.command == "freeze":
        card = read_json(args.input)
        validate(card)
        with Path(args.card).open("x", encoding="utf-8") as out:
            json.dump(card, out, ensure_ascii=False, indent=2)
    else:
        card, obs = read_json(args.card), read_json(args.input)
        journal = Path(args.card + ".result")
        if journal.exists():
            result = read_json(journal)
            if ts(obs["as_of"]) < ts(result["as_of"]):
                raise ValueError("cannot replay earlier than the recorded outcome")
            result = dict(result, historical=True)
        else:
            result = decide(card, obs)
            if result["state"] in {"已触发", "已失效", "已到期"}:
                with journal.open("x", encoding="utf-8") as out:
                    json.dump(result, out, ensure_ascii=False, indent=2)
        print(json.dumps(result))

if __name__ == "__main__":
    main()
