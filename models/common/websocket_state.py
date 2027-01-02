"""
What the Odoo processes share about the WebSocket connection of an instance.

Several processes can want to connect the same Home Assistant instance: with
workers > 0 every cron process runs the monitor, and a restart is requested in
an HTTP process. Two connections would write every event twice, so a process
needs the claim of the instance first (InstanceClaim, a PostgreSQL advisory
lock). The state of the connection and the restart requests are system
parameters, like the heartbeat.
"""
import hashlib
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import psycopg2

from odoo.sql_db import connection_info_for, db_connect

from odoo.addons.odoo_ha_addon.models.common.ws_config import WS_STATE_QUERY_TIMEOUT

_logger = logging.getLogger(__name__)

CONNECTED = 'connected'
CONNECTING = 'connecting'
ERROR = 'error'
DISCONNECTED = 'disconnected'

# First key of the advisory locks of this module; the second is the instance.
# PostgreSQL keeps advisory locks per database, so other databases are separate.
_LOCK_CLASS = 0x48415753

_PARAMETER_KINDS = ('heartbeat', 'state', 'restart', 'data')

# Nothing is saved while the module is being uninstalled or once it is gone:
# another process can still run the code, and the row would stay for ever. The
# state 'to remove' is committed before the uninstallation deletes the parameters.
_PARAMETER_ROW = """
         SELECT %s, %s, 1, 1, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
          WHERE EXISTS (SELECT FROM ir_module_module
                         WHERE name = 'odoo_ha_addon' AND state NOT IN ('to remove', 'uninstalled'))
"""

_SAVE_PARAMETER = f"""
    INSERT INTO ir_config_parameter (key, value, create_uid, write_uid, create_date, write_date)
         {_PARAMETER_ROW}
    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = EXCLUDED.write_date
"""

# Every request gets a higher number than the one before (the time, if possible)
_REQUEST_RESTART = f"""
    INSERT INTO ir_config_parameter AS p (key, value, create_uid, write_uid, create_date, write_date)
         {_PARAMETER_ROW}
    ON CONFLICT (key) DO UPDATE SET write_date = EXCLUDED.write_date, value = CASE
           WHEN p.value ~ '^[0-9]+[.][0-9]+$'
           THEN GREATEST(p.value::numeric + 0.001, EXCLUDED.value::numeric)::text
           ELSE EXCLUDED.value END
      RETURNING value
"""


def parameter_key(kind, db_name, instance_id):
    # With the database name: a copy of a database does not inherit the state
    return f'odoo_ha_addon.ws_{kind}_{db_name}_instance_{instance_id}'


def parameter_keys(db_name, instance_id):
    return [parameter_key(kind, db_name, instance_id) for kind in _PARAMETER_KINDS]


def config_fingerprint(ha_url, ha_token):
    """Tells whether the configuration is still the same, without the token itself"""
    return hashlib.sha256(f'{ha_url}\n{ha_token}'.encode()).hexdigest()


def _load(value):
    try:
        state = json.loads(value or '{}')
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


class ClaimLost(Exception):
    """The database connection that holds the claim is gone, and the claim with it"""


class InstanceClaim:
    """
    The right to connect one Home Assistant instance, held by one process.

    It is a session lock on a database connection of its own (not from the
    pool of Odoo, which closes and reuses connections). PostgreSQL releases it
    as soon as that connection ends, also when the process is killed.
    """

    def __init__(self, db_name, instance_id, connection):
        self.db_name = db_name
        self.instance_id = instance_id
        self._connection = connection
        # The connection is used from the asyncio thread of the service: one
        # query at a time, and never in the event loop itself
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ws_claim_')

    @classmethod
    def acquire(cls, db_name, instance_id):
        """Returns the claim, or None while another connection holds it"""
        info = dict(connection_info_for(db_name)[1])
        # Notice a dead network within seconds, on both ends
        info.update(keepalives=1, keepalives_idle=10, keepalives_interval=5, keepalives_count=3,
                    tcp_user_timeout=20000)
        connection = psycopg2.connect(**info)
        try:
            connection.autocommit = True
            with connection.cursor() as cr:
                cr.execute("""
                    SET statement_timeout = %s;
                    SET tcp_keepalives_idle = 30;
                    SET tcp_keepalives_interval = 10;
                    SET tcp_keepalives_count = 3
                """, [WS_STATE_QUERY_TIMEOUT * 1000])
                cr.execute("SELECT pg_try_advisory_lock(%s, %s)", [_LOCK_CLASS, instance_id])
                if cr.fetchone()[0]:
                    return cls(db_name, instance_id, connection)
        except BaseException:
            connection.close()
            raise
        connection.close()
        return None

    def release(self):
        self.executor.shutdown(wait=False)
        self._connection.close()

    def _execute(self, query, params):
        try:
            with self._connection.cursor() as cr:
                cr.execute(query, params)
                return cr.fetchone() if cr.description else None
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
            if self._connection.closed:
                raise ClaimLost(str(e).strip()) from e
            raise

    def read_config(self):
        """
        (API URL, token, restart request) as committed now; None when the
        instance is deleted or archived, the configuration is incomplete or
        the module is about to be uninstalled
        """
        try:
            row = self._execute("""
                SELECT i.api_url, i.api_token, p.value
                  FROM ha_instance i
             LEFT JOIN ir_config_parameter p ON p.key = %s
                 WHERE i.id = %s AND i.active
                   AND NOT EXISTS (SELECT FROM ir_module_module
                                    WHERE name = 'odoo_ha_addon' AND state = 'to remove')
            """, [parameter_key('restart', self.db_name, self.instance_id), self.instance_id])
        except (psycopg2.errors.UndefinedTable, psycopg2.errors.UndefinedColumn):
            return None  # the module was uninstalled
        return row if row and row[0] and row[1] else None

    def read_state(self):
        row = self._execute("SELECT value FROM ir_config_parameter WHERE key = %s",
                            [parameter_key('state', self.db_name, self.instance_id)])
        return _load(row and row[0])

    def write_state(self, state):
        self._execute(_SAVE_PARAMETER, [
            parameter_key('state', self.db_name, self.instance_id), json.dumps(state)])

    def write_data_time(self, timestamp):
        """Until when Odoo has everything Home Assistant reported (see get_data_times)"""
        self._execute(_SAVE_PARAMETER, [
            parameter_key('data', self.db_name, self.instance_id), f'{timestamp:.0f}'])


def request_restart(db_name, instance_id):
    """
    Ask the process that holds the claim to connect again. Returns the number
    of the request, or None when the module is being uninstalled.
    """
    with db_connect(db_name).cursor() as cr:
        # Wait for a request that is made at the same time instead of failing
        cr.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        cr.execute(_REQUEST_RESTART, [parameter_key('restart', db_name, instance_id), f'{time.time():.3f}'])
        row = cr.fetchone()
        cr.commit()
    return row and row[0]


def is_restart_done(state, request):
    """Whether the service has connected again for this request, or for a later one that replaced it"""
    return state['claimed'] and _restart_number(state.get('restart')) >= _restart_number(request)


def _restart_number(request):
    try:
        return float(request or 0)
    except ValueError:
        return 0


def get_connection_state(db_name, instance_id):
    """
    The state of the connection, whichever process has it. Keys:

    - claimed: a process takes care of the instance
    - status: CONNECTED, CONNECTING, ERROR (it waits longer before it tries
      again) or DISCONNECTED (nobody takes care of the instance)
    - reason, next_attempt (UTC timestamp), config, restart: as written by
      HassWebSocketService._report
    - last_restart: time of the last restart request
    """
    heartbeat_key, state_key, restart_key = (
        parameter_key(kind, db_name, instance_id) for kind in ('heartbeat', 'state', 'restart'))
    interval_key = 'odoo_ha_addon.ha_ws_heartbeat_interval'
    with db_connect(db_name).cursor() as cr:
        cr.execute("SET LOCAL statement_timeout = %s", [WS_STATE_QUERY_TIMEOUT * 1000])
        cr.execute("""
            SELECT EXISTS (
                SELECT FROM pg_locks
                 WHERE locktype = 'advisory' AND granted
                   AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
                   AND classid = %s AND objid = %s AND objsubid = 2
            )
        """, [_LOCK_CLASS, instance_id])
        claimed = cr.fetchone()[0]
        cr.execute("SELECT key, value FROM ir_config_parameter WHERE key IN %s",
                   [(heartbeat_key, state_key, restart_key, interval_key)])
        values = dict(cr.fetchall())

    state = _load(values.get(state_key))
    state['claimed'] = claimed
    state['last_restart'] = _restart_number(values.get(restart_key))
    if not claimed:
        state['status'] = DISCONNECTED
    elif state.get('status') not in (CONNECTED, ERROR):
        state['status'] = CONNECTING
    elif state['status'] == CONNECTED and _is_stale(values.get(heartbeat_key), values.get(interval_key)):
        # The process still runs, but its connection does nothing any more
        state['status'] = DISCONNECTED
    return state


def get_data_times(cr, instance_ids):
    """
    {instance_id: UTC datetime without time zone} of the last sign of life from
    Home Assistant on a connection whose states had all been fetched. Instances
    that never had such a connection are missing.

    A connection alone says nothing about the data: this time only moves on when
    a message (an event, or the answer to a ping) really arrives.
    """
    keys = {parameter_key('data', cr.dbname, instance_id): instance_id for instance_id in instance_ids}
    if not keys:
        return {}
    # Not get_param: the value is written by another process, past the cache
    cr.execute("SELECT key, value FROM ir_config_parameter WHERE key IN %s", [tuple(keys)])
    return {
        keys[key]: datetime.fromtimestamp(int(value), timezone.utc).replace(tzinfo=None)
        for key, value in cr.fetchall() if re.fullmatch('[0-9]{1,11}', value or '')
    }


def _is_stale(heartbeat, interval):
    try:
        beat = datetime.strptime(heartbeat, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return True
    try:
        interval = min(max(int(interval), 1), 60)
    except (TypeError, ValueError):
        interval = 10
    return time.time() - beat.timestamp() > max(30, 3 * interval)
