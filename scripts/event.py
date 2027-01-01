"""Create a browser-compatible receipt. Test strings via argv; exact data via stdin."""
import hashlib
import json
import os
import sys
import uuid

event = sys.argv[1].encode("utf-8") if len(sys.argv) == 2 else sys.stdin.buffer.read()
salt = os.urandom(32)
print(json.dumps({
    "version": 1, "id": str(uuid.uuid4()), "salt": salt.hex(),
    "commitment": "0x"+hashlib.sha256(b"Faravel Log v1\n"+salt+event).hexdigest(),
}, indent=2))
