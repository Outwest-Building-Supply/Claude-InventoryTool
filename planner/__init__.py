"""Outwest Replenishment Planner (rebuild).

planner/checks.py holds the pre-draft checks the error tests call (Session 6
API; all 14 built in Session 7). planner/rules.py loads the rules tables and
planner/plan.py holds the stock position math. planner/sheet.py (2026-12-15)
is the sheet builder: it runs every applicable check on one sheet. Do not
weaken a test to make it pass: fix the check.
"""
