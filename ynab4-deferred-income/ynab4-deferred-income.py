#!/usr/bin/env python3
"""Write a hold plan for apply-holds.mjs from a zipped YNAB4 budget.

Sums "Income for next month" transactions (including split lines) on
on-budget accounts per month. Those are the exact amounts the Actual
budget has to hold for next month after a YNAB4 import.

Usage:
    ./ynab4-deferred-income.py "Budget~1234.ynab4.zip" --out ynab-holds.json
"""

import argparse
import collections
import json
import math
import posixpath
import re
import sys
import zipfile

DEFERRED_INCOME = "Category/__DeferredIncome__"


def knowledge_recentness(knowledge):
    # "A-28412,B-3245,..." -> 28412 + 3245 + ..., as Actual's importer does.
    return sum(int(part.split("-")[1]) for part in knowledge.split(","))


def amount_to_cents(amount):
    # Same as Actual's amountToInteger (Math.round rounds halves up).
    return math.floor(amount * 100 + 0.5)


# Reads the zip the same way as Actual's YNAB4 importer, so the plan matches
# what was imported.
def read_full_budget(budget_zip):
    names = budget_zip.namelist()
    root = ""
    root_match = re.search(r"[^/]*\.ynab4", names[0])
    if root_match:
        root = root_match.group(0) + "/"
    meta = json.loads(budget_zip.read(root + "Budget.ymeta"))
    data_folder = posixpath.join(root, meta["relativeDataFolderName"])

    # The most recent device with full knowledge. On a tie the importer takes
    # the last one in zip order, hence >=.
    devices_folder = posixpath.join(data_folder, "devices")
    latest_device = None
    latest_recentness = -1
    for name in names:
        if not name.startswith(devices_folder) or name.endswith("/"):
            continue
        try:
            device = json.loads(budget_zip.read(name))
        except json.JSONDecodeError:
            continue
        if not device.get("hasFullKnowledge"):
            continue
        recentness = knowledge_recentness(device["knowledge"])
        if recentness >= latest_recentness:
            latest_device = device
            latest_recentness = recentness
    if latest_device is None:
        raise SystemExit(f"No device with full knowledge found in {data_folder}")
    knowledge_in_file = latest_device.get("knowledgeInFullBudgetFile")
    if (
        knowledge_in_file is not None
        and knowledge_in_file != latest_device["knowledge"]
    ):
        print(
            "Warning: Budget.yfull is older than the device's changes (.ydiff "
            "files). Actual's importer reads the same file, so the plan matches "
            "the import, but both miss the newest changes.",
            file=sys.stderr,
        )
    yfull_name = posixpath.join(
        data_folder, latest_device["deviceGUID"], "Budget.yfull"
    )
    return json.loads(budget_zip.read(yfull_name))


def deferred_income_by_month(budget):
    on_budget_account_ids = set()
    for account in budget["accounts"]:
        if account["onBudget"] and not account.get("isTombstone"):
            on_budget_account_ids.add(account["entityId"])

    cents_by_month = collections.Counter()
    for transaction in budget["transactions"]:
        if (
            transaction.get("isTombstone")
            or transaction["accountId"] not in on_budget_account_ids
        ):
            continue
        month = transaction["date"][:7]
        if transaction.get("categoryId") == DEFERRED_INCOME:
            cents_by_month[month] += amount_to_cents(transaction["amount"])
        for sub_transaction in transaction.get("subTransactions") or []:
            if (
                not sub_transaction.get("isTombstone")
                and sub_transaction.get("categoryId") == DEFERRED_INCOME
            ):
                cents_by_month[month] += amount_to_cents(sub_transaction["amount"])
    return cents_by_month


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("budget_zip", help="zipped .ynab4 budget folder")
    parser.add_argument("--out", required=True, help="plan file to write")
    args = parser.parse_args()

    with zipfile.ZipFile(args.budget_zip) as budget_zip:
        budget = read_full_budget(budget_zip)
    cents_by_month = deferred_income_by_month(budget)

    # A month whose deferred income nets to 0 or less (e.g. a refund booked
    # to "Income for next month") has nothing to hold. Leaving it out keeps
    # the plan from removing an existing hold or failing plan checks.
    plan = {}
    for month, cents in sorted(cents_by_month.items()):
        if cents > 0:
            plan[month] = cents
        else:
            print(
                f"Skipping {month}: deferred income is {cents / 100:.2f}",
                file=sys.stderr,
            )
    with open(args.out, "w") as plan_file:
        plan_file.write(json.dumps(plan, indent=2) + "\n")
    total = sum(plan.values()) / 100
    print(
        f"{len(plan)} month(s) with income for next month, {total:.2f} in total. Plan written to {args.out}.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
