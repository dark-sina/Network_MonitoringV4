"""netmon._legacy — the retired v3 CustomTkinter UI.

Nothing in this package is reachable from the current application:
``network_monitor4.py`` starts ``app4`` (PySide6), and no v4 code imports a
module from here. It is kept only as a reference for the v3 behaviour while
the remaining features are ported.

The v3 backend modules it uses (icmp, history_db, win_boost, net_info,
data_tables, updater, admin, firewall, tabs.security_audit) stay in
``netmon/`` because v4 imports them as a library — do not move those here.

Importing anything in this package pulls in Tk, CustomTkinter and matplotlib.
Nothing is displayed: ``app.NetMonV2`` is never constructed.
"""
