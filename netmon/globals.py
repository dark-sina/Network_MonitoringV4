"""
netmon.globals
────────────────
Single aggregation point: pulls together everything defined in the
lower-level modules (imports, constants, helper functions/classes) so
that the UI layer (the NetMonV2 mixins) can simply do::

    from netmon.globals import *

exactly like they could reach every name directly in the original
single-file version of this program. This keeps the mixin split
(next section) a pure mechanical move of code with zero behavior
change — nothing had to be rewritten to "find" its dependencies.
"""
from netmon._base import *
from netmon.win_tcp_estats import *
from netmon.admin import *
from netmon.ui_theme import *
from netmon.data_tables import *
from netmon.net_usage import *
from netmon.helpers import *
from netmon.icmp import *
from netmon.net_info import *
from netmon.win_boost import *
from netmon.firewall import *
from netmon.history_db import *
from netmon.automation import *
from netmon.help_texts import *

__all__ = [n for n in list(globals()) if not n.startswith("__")]
