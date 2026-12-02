from argparse import ArgumentParser, ArgumentTypeError


def main(hours: int = 24, top_n: int = 10):
    from app.daily_runner import run_daily_pipeline

    return run_daily_pipeline(hours=hours, top_n=top_n)


def positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise ArgumentTypeError("must be a positive integer")
    return number


if __name__ == "__main__":
    parser = ArgumentParser(description="Collect, summarize, and email recent AI news")
    parser.add_argument("hours", type=positive_int, nargs="?", default=24, help="publication window in hours")
    parser.add_argument("top_n", type=positive_int, nargs="?", default=10, help="maximum stories in the email")
    args = parser.parse_args()
    raise SystemExit(0 if main(hours=args.hours, top_n=args.top_n)["success"] else 1)

