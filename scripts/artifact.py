import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
compiled = json.loads((root / "artifacts/compiled.json").read_text())
contract = compiled["contracts"]["contracts/FaravelLog.sol:FaravelLog"]
(root / "contract.json").write_text(json.dumps({
    "compiler": compiled["version"], "evm": "paris", "optimizer": True,
    "abi": contract["abi"], "bytecode": "0x" + contract["bin"],
    "runtime": "0x" + contract["bin-runtime"], "selectors": contract["hashes"],
}, indent=2) + "\n")
