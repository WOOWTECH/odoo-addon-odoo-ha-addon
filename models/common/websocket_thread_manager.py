"""
WebSocket Thread Manager
管理在背景執行緒中運行的 WebSocket 服務

Every process may call these functions. Only the one that gets the claim of an
instance (see websocket_state) runs its service; the thread keeps the claim
until it ends. A restart is a request in the database, which the thread that
has the claim picks up within about a second, whichever process it is in. The
same goes for a changed URL or token, and for an instance that is archived or
deleted.
"""
import asyncio
import logging
import threading
import time

import psycopg2

from odoo.addons.odoo_ha_addon.models.common.error_policy import public_error
from odoo.addons.odoo_ha_addon.models.common.websocket_state import (
    CONNECTED,
    CONNECTING,
    ClaimLost,
    InstanceClaim,
    config_fingerprint,
    get_connection_state,
    is_restart_done,
    request_restart,
)
from odoo.addons.odoo_ha_addon.models.common.ws_config import (
    WS_CLOSE_TIMEOUT,
    WS_CONFIG_TIMEOUT,
    WS_DRAIN_TIMEOUT,
    WS_RESTART_TIMEOUT,
    WS_RETRY_SLEEP,
    WS_TAKE_OVER_DELAY,
    WS_THREAD_JOIN_TIMEOUT,
)

_logger = logging.getLogger(__name__)

# 本行程的執行緒：{db_name: {instance_id: {'thread': ..., 'stop_event': ..., 'instance_name': ...}}}
_websocket_connections = {}
_connections_lock = threading.Lock()  # 保護 _websocket_connections；不可在持有時等待執行緒

# 重啟冷卻時間（秒）：防止短時間內重複重啟
_RESTART_COOLDOWN = 5


def _run_websocket_in_thread(db_name, instance_id, claim, stop_event):
    """
    在執行緒中運行 WebSocket 服務
    這個函數會被 threading.Thread 調用

    Args:
        db_name: 資料庫名稱
        instance_id: HA Instance ID
        claim: 這個實例的 InstanceClaim，執行緒結束時釋放
        stop_event: 該實例專用的停止事件
    """
    _logger.info(f"WebSocket thread started for database: {db_name}, instance: {instance_id}")
    # 建立新的 event loop（因為執行緒沒有 event loop）
    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_supervise(db_name, instance_id, claim, stop_event))
    except Exception as e:
        _logger.error(f"Fatal error in WebSocket thread for {db_name} instance {instance_id}: {e}", exc_info=True)
    finally:
        # Last, so that the next connection starts after the last write of this one
        claim.release()
        loop.close()
        with _connections_lock:
            instances = _websocket_connections.get(db_name, {})
            # Keep the record of a newer thread
            if instances.get(instance_id, {}).get('thread') is threading.current_thread():
                del instances[instance_id]
            if not instances:
                _websocket_connections.pop(db_name, None)
        _logger.info(f"WebSocket thread stopped for database: {db_name}, instance: {instance_id}")


async def _supervise(db_name, instance_id, claim, stop_event):
    """Run the service with the configuration in the database until it has to stop"""
    # 延遲導入，避免循環依賴
    from .hass_websocket_service import HassWebSocketService

    loop = asyncio.get_running_loop()
    name = f"{db_name} instance {instance_id}"
    service = task = config = None
    deadline = loop.time() + WS_CONFIG_TIMEOUT
    try:
        await _take_over(claim, stop_event)
        while not stop_event.is_set():
            try:
                new_config = await loop.run_in_executor(claim.executor, claim.read_config)
            except ClaimLost as e:
                # PostgreSQL gives the claim to the next process that asks
                _logger.warning(f"Database connection lost, stopping the WebSocket service for {name}: {e}")
                return
            except psycopg2.Error as e:
                _logger.warning(f"Could not read the configuration of {name}: {e}")
                new_config = config

            if new_config and not service:
                url, token, restart = new_config
                service = HassWebSocketService(
                    db_name=db_name, ha_url=url, ha_token=token, instance_id=instance_id,
                    claim=claim, restart_request=restart)
                task = asyncio.create_task(service.connect_and_listen())
            elif new_config and new_config != config:
                _logger.info(f"Restart requested or configuration changed, connecting again: {name}")
                service.reconnect(*new_config)
            elif not new_config and (service or loop.time() > deadline):
                # Not at once: the caller may not have committed a new instance yet
                _logger.info(f"Instance deleted, archived or incomplete, or module being uninstalled; stopping the WebSocket service for {name}")
                return
            config = new_config

            if task and task.done():
                if task.exception():
                    _logger.error(f"WebSocket service failed for {name}: {task.exception()}")
                return  # the cron monitor starts a new one
            await _sleep(stop_event, WS_RETRY_SLEEP)
    finally:
        if service:
            _logger.info(f"Shutting down WebSocket service for {name}...")
            service.stop()
            await asyncio.wait({task}, timeout=WS_CLOSE_TIMEOUT)
            if not task.done():
                _logger.warning(f"WebSocket service shutdown timed out for {name}")
                task.cancel()
            await service.drain(WS_DRAIN_TIMEOUT)
        await _hand_over(claim)


async def _take_over(claim, stop_event):
    """
    When the previous process did not end its connection in order, it may only
    have lost its claim (its database connection) and not have noticed yet:
    give it the time to close the connection to Home Assistant.
    """
    loop = asyncio.get_running_loop()
    try:
        state = await loop.run_in_executor(claim.executor, claim.read_state)
        if not state or state.get('released'):
            return
        if state.get('status') == CONNECTED:
            await loop.run_in_executor(claim.executor, claim.write_state, dict(state, status=CONNECTING))
    except (ClaimLost, psycopg2.Error) as e:
        _logger.warning(f"Could not read the last connection state of instance {claim.instance_id}: {e}")
    await _sleep(stop_event, WS_TAKE_OVER_DELAY)


async def _hand_over(claim):
    """Tell the next process that this one has no connection any more"""
    def write():
        claim.write_state(dict(claim.read_state(), released=True))

    try:
        await asyncio.get_running_loop().run_in_executor(claim.executor, write)
    except (ClaimLost, psycopg2.Error) as e:
        _logger.info(f"Could not store the end of the connection of instance {claim.instance_id}: {e}")


async def _sleep(stop_event, seconds):
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while not stop_event.is_set() and loop.time() < end:
        await asyncio.sleep(min(0.1, seconds))


def _start_instance(db_name, instance):
    """
    Start the service of a ha.instance, unless a process already has it.

    Returns:
        bool: 服務是否在運行（由本行程或其他行程）
    """
    if get_connection_state(db_name, instance.id)['claimed']:
        _logger.debug(f"WebSocket service already running for {db_name} instance {instance.id}")
        return True
    claim = InstanceClaim.acquire(db_name, instance.id)
    if not claim:
        return True  # another process was faster

    stop_event = threading.Event()
    try:
        thread = threading.Thread(
            target=_run_websocket_in_thread,
            args=(db_name, instance.id, claim, stop_event),
            daemon=True,  # daemon thread 會在主程序結束時自動結束
            name=f"HomeAssistantWebSocket-{db_name}-Instance-{instance.id}"
        )
        with _connections_lock:
            _websocket_connections.setdefault(db_name, {})[instance.id] = {
                'thread': thread,
                'stop_event': stop_event,
                'instance_name': instance.name,
            }
            thread.start()
    except BaseException:
        claim.release()
        raise
    _logger.info(f"WebSocket service thread started for {db_name} instance {instance.id} ({instance.name})")
    return True


def start_websocket_service(env, instance_id=None):
    """
    啟動 WebSocket 服務在背景執行緒中

    Args:
        env: Odoo environment
        instance_id: 特定實例 ID；None 表示所有活躍實例

    Returns:
        list: 已啟動（或原本就在運行）的實例 ID；沒有啟動的不在內
    """
    db_name = env.cr.dbname
    if instance_id:
        instances = env['ha.instance'].sudo().browse(instance_id).exists().filtered('active')
    else:
        instances = env['ha.instance'].sudo().search([('active', '=', True)])
    if not instances:
        _logger.warning(f"No active HA instances found for database {db_name}")
        return []

    running_ids = []
    for instance in instances:
        if not instance.api_url or not instance.api_token:
            _logger.warning(
                f"HA instance {instance.id} ({instance.name}) configuration incomplete, "
                f"cannot start WebSocket service"
            )
            continue
        try:
            if _start_instance(db_name, instance):
                running_ids.append(instance.id)
        except Exception as e:
            _logger.error(f"Failed to start WebSocket service for {db_name} instance {instance.id}: {e}")
    return running_ids


def stop_websocket_service(db_name=None, instance_id=None):
    """
    停止本行程的 WebSocket 服務

    Args:
        db_name: 資料庫名稱（None 表示停止所有資料庫）
        instance_id: 實例 ID（None 表示停止該資料庫的所有實例）
    """
    with _connections_lock:
        connections = [
            (f"{db} instance {instance}", conn)
            for db, instances in _websocket_connections.items() if db_name in (None, db)
            for instance, conn in instances.items() if instance_id in (None, instance)
        ]
    if not connections:
        _logger.info(f"No WebSocket service to stop in this process (database: {db_name}, instance: {instance_id})")
        return

    # All at once, then wait. Not under the lock: a thread needs it to end
    for _name, conn in connections:
        conn['stop_event'].set()
    deadline = time.monotonic() + WS_THREAD_JOIN_TIMEOUT
    for name, conn in connections:
        if conn['thread'] is not threading.current_thread():
            conn['thread'].join(timeout=max(deadline - time.monotonic(), 0))
        if conn['thread'].is_alive():
            _logger.warning(f"WebSocket thread for {name} did not stop in time")
        else:
            _logger.info(f"WebSocket service stopped for {name}")


def wait_for_released_claims(env):
    """
    等待所有行程結束連線（模組移除時；其他行程約一秒內會發現，見 InstanceClaim.read_config）

    Returns:
        bool: 是否都已結束
    """
    deadline = time.monotonic() + WS_THREAD_JOIN_TIMEOUT
    for instance in env['ha.instance'].sudo().with_context(active_test=False).search([]):
        while get_connection_state(env.cr.dbname, instance.id)['claimed']:
            if time.monotonic() > deadline:
                _logger.warning(f"The WebSocket service of {env.cr.dbname} instance {instance.id} did not stop in time")
                return False
            time.sleep(0.1)
    return True


def is_websocket_service_running(env, instance_id=None):
    """
    檢查 WebSocket 是否已連線（不論服務在哪個行程）

    A service that waits before its next attempt is not running: requests to
    Home Assistant would only time out. See get_connection_state for the reason.

    Args:
        env: Odoo environment
        instance_id: 特定實例 ID；None 表示檢查是否有任何實例已連線

    Returns:
        bool
    """
    db_name = env.cr.dbname
    instance_ids = [instance_id] if instance_id else env['ha.instance'].sudo().search([('active', '=', True)]).ids
    try:
        return any(get_connection_state(db_name, i)['status'] == CONNECTED for i in instance_ids)
    except Exception as e:
        _logger.warning(f"WebSocket status check failed (returning False): {e}")
        return False


def is_config_changed(env, instance_id):
    """
    檢查 URL 或令牌是否與目前連線使用的不同（執行中的服務約一秒內會自行採用新設定）

    Returns:
        bool
    """
    instance = env['ha.instance'].sudo().browse(instance_id).exists()
    state = get_connection_state(env.cr.dbname, instance_id)
    if not instance or not state['claimed'] or not state.get('config'):
        return False
    return state['config'] != config_fingerprint(instance.api_url, instance.api_token)


def is_rejected(env, instance_id):
    """
    檢查 HA 是否已拒絕目前的令牌，且下次嘗試的時間還沒到

    Home Assistant counts a rejected REST request as a failed login as well, so
    the scheduled jobs must not fall back to the REST API then. The service
    makes the next attempt; a new URL or token or a restart ends this at once.

    Returns:
        bool
    """
    try:
        state = get_connection_state(env.cr.dbname, instance_id)
    except Exception as e:
        _logger.warning(f"WebSocket status check failed (returning False): {e}")
        return False
    if not state.get('rejections'):
        return False
    if not state['claimed'] and (state.get('next_attempt') or 0) <= time.time():
        return False  # no service that would make the next attempt
    instance = env['ha.instance'].sudo().browse(instance_id).exists()
    return bool(instance) and state.get('config') == config_fingerprint(instance.api_url, instance.api_token)


def restart_websocket_service(env, instance_id=None, force=False):
    """
    重啟 WebSocket 服務：立即重新連線，不論服務在哪個行程、是否正在等待

    Args:
        env: Odoo environment
        instance_id: HA Instance ID；None 表示重啟所有活躍實例
        force: 若為 True，忽略冷卻時間強制重啟

    Returns:
        dict: {'success': bool, 'message': str, 'skipped': bool, 'restarted_count': int}
    """
    if instance_id:
        return _restart_instance(env, instance_id, force)

    instances = env['ha.instance'].sudo().search([('active', '=', True)])
    results = [_restart_instance(env, instance.id, True) for instance in instances]
    failed = [result['message'] for result in results if not result['success']]
    count = len(results) - len(failed)
    if failed:
        return _restart_result(env._('Restart failed: %s') % '\n'.join(failed), count=count)
    return _restart_result(env._('All WebSocket services restarted (%d instances)') % count, count=count, success=True)


def _restart_result(message, success=False, skipped=False, count=0):
    return {'success': success, 'message': message, 'skipped': skipped, 'restarted_count': count}


def _restart_instance(env, instance_id, force):
    db_name = env.cr.dbname
    instance = env['ha.instance'].sudo().browse(instance_id).exists()
    if not instance.active or not instance.api_url or not instance.api_token:
        return _restart_result(env._(
            'The instance no longer exists or is archived, or its API URL or access token is missing'))

    try:
        state = get_connection_state(db_name, instance_id)
        remaining = _RESTART_COOLDOWN - (time.time() - state['last_restart'])
        if not force and 0 < remaining <= _RESTART_COOLDOWN:
            _logger.warning(f"Skipping restart for {db_name} instance {instance_id}: too soon after the last one")
            return _restart_result(env._('Restart too frequent, please wait %d seconds') % (int(remaining) + 1), skipped=True)

        _logger.info(f"Restarting WebSocket service for {db_name} instance {instance_id}")
        request = request_restart(db_name, instance_id)
        if not request:
            return _restart_result(env._('The module is being uninstalled.'))
        deadline = time.monotonic() + WS_RESTART_TIMEOUT
        while True:
            # Whoever has the claim reports the last request when it connects again
            state = get_connection_state(db_name, instance_id)
            if is_restart_done(state, request):
                break
            if not state['claimed'] and not start_websocket_service(env, instance_id):
                return _restart_result(env._('Restart failed: %s') % env._('The server log has the details.'))
            if time.monotonic() > deadline:
                _logger.error(f"The WebSocket service of {db_name} instance {instance_id} did not react to a restart")
                return _restart_result(env._(
                    'The current connection did not end in time. It is replaced as soon as it ends.'))
            time.sleep(0.1)
    except Exception as e:
        reason, _code = public_error(
            env, e, f"Failed to restart WebSocket service for {db_name} instance {instance_id}", _logger)
        return _restart_result(env._('Restart failed: %s') % reason)

    return _restart_result(env._('WebSocket service restarted (instance %d)') % instance_id, success=True, count=1)
