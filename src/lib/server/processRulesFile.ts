// Server-only reader for rules/rule_inventory.csv (read-only process rules,
// PR #36). Imported by src/app/api/rules/route.ts only, so the file is traced
// into that one function (next.config.ts outputFileTracingIncludes also names
// it). A missing file gives available=false, never an error.

import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { processRulesFrom } from '../api/rulesHandlers.ts';

export const RULE_INVENTORY_PATH = path.join(process.cwd(), 'rules', 'rule_inventory.csv');

export const processRulesFromFile = processRulesFrom(() => readFile(RULE_INVENTORY_PATH, 'utf8'));
