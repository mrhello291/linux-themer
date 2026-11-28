"""Operations: the only code that changes the machine. Importing this package
registers every kind, so ledger entries can always be checked and undone."""
from themer.ops import block, copy, dconf, generated, jsonfile, keyfile, link, run  # noqa: F401
from themer.ops.base import REGISTRY, Check, Context, Op, op_class  # noqa: F401
