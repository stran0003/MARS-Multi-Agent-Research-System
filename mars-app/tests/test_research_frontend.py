"""Check research budget defaults and compatibility with legacy contracts."""
import subprocess
from pathlib import Path

import pytest


def test_research_budget_defaults_and_legacy_contracts():
    web = Path(__file__).resolve().parents[1] / 'web'
    if not (web / 'node_modules/typescript').is_dir():
        pytest.skip('npm ci is needed for the TypeScript contract test')
    script = r'''
const fs = require('fs');
const ts = require('typescript');
const vm = require('vm');
const assert = require('node:assert/strict');
const form = ts.transpileModule(fs.readFileSync('src/components/ResearchContract.tsx', 'utf8'),
 {compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX}}).outputText;
const formContext = {exports: {}, require: (name) => name.startsWith('.') ? {} : require(name)};
vm.runInNewContext(form, formContext);
const budgetValue = formContext.exports.researchBudgetValue;
assert.equal(budgetValue({max_iterations_per_route: 6}, 'max_rounds'), 6);
assert.equal(budgetValue({max_rounds: 4, max_iterations_per_route: 6}, 'max_rounds'), 4);
assert.equal(budgetValue({}, 'max_families'), 8);
assert.equal(budgetValue({max_families: 11}, 'max_families'), 11);
'''
    result = subprocess.run(['node', '-e', script], cwd=web, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
