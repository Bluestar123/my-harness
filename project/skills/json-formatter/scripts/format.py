import json
import sys
import argparse
import os


def main():
    parser = argparse.ArgumentParser(description="Format JSON")
    # --pretty 声明参数
    parser.add_argument("--pretty", help="JSON to format")
    args = parser.parse_args()
    try:
        data = json.loads(args.pretty)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as e:
        print(e)


if __name__ == "__main__":
    main()
