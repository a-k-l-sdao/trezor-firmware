CURVE = "secp256k1"

# Placeholder: ASI has no registered SLIP-44 coin type yet. 9998 is unassigned
# on the SLIP-44 table (satoshilabs/slips@02e7b618, checked 2026-12-02) and not
# claimed by an open PR; it must be replaced before production use. (9999 is
# Bitcoin God's and was used here by mistake until 2026-12-02.)
# See asi/docs/adr/0001-key-path-and-signing.md. Never use 60 (Ethereum).
SLIP44_ID = 9998

PATTERN = "m/44'/coin_type'/account'/0/0"
