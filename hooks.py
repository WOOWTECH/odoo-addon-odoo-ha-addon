import logging

_logger = logging.getLogger(__name__)

def _check_python_dependencies(raise_on_missing=True):
    """
    檢查必要的 Python 依賴是否已安裝。

    安全性：不再於執行期以 pip 安裝套件（未鎖版本／雜湊、會改動系統
    Python）。websockets 必須預先安裝在 Odoo image 中（requirements.txt），
    manifest 以 external_dependencies 宣告，缺少時 Odoo 會拒絕安裝模組。
    """
    required_packages = {
        'websockets': 'websockets>=10.0',
    }

    missing = []
    for package, pip_spec in required_packages.items():
        try:
            __import__(package)
            _logger.debug("✓ %s is installed", package)
        except ImportError:
            missing.append(pip_spec)

    if missing:
        message = (
            "Missing Python package(s) for odoo_ha_addon: %s. "
            "Install them in the Odoo image (pip install %s) and restart Odoo."
            % (', '.join(missing), ' '.join(missing))
        )
        if raise_on_missing:
            raise ImportError(message)
        _logger.error(message)
        return False
    return True

def pre_init_hook(cr):
    """
    在模組安裝前執行，檢查必要的 Python 依賴
    如果依賴缺失，將拋出錯誤並提供安裝指引（不會自動安裝）
    """
    _check_python_dependencies()

def post_init_hook(env):
    """
    在模組安裝後執行的 Hook
    自動將 admin 使用者加入 HA Manager 群組，確保初次安裝後可以立即使用
    """
    _logger.info("=" * 60)
    _logger.info("Initializing Home Assistant addon...")
    _logger.info("=" * 60)

    try:
        # 取得 HA Manager 群組
        ha_manager_group = env.ref('odoo_ha_addon.group_ha_manager')

        # 取得 admin 使用者 (通常 login='admin' 且 id=2)
        admin_user = env.ref('base.user_admin')

        # 將 admin 加入 HA Manager 群組
        if admin_user and ha_manager_group:
            if ha_manager_group not in admin_user.groups_id:
                admin_user.write({'groups_id': [(4, ha_manager_group.id)]})
                _logger.info(f"✓ Added user '{admin_user.login}' to Home Assistant Manager group")
                _logger.info(f"  User can now access HA settings and configure instances")
            else:
                _logger.info(f"✓ User '{admin_user.login}' already has Home Assistant Manager permissions")
        else:
            _logger.warning("⚠ Could not find admin user or HA Manager group")
            _logger.warning("  Please manually grant 'Home Assistant Manager' permissions to users")

    except Exception as e:
        _logger.warning(f"⚠ Failed to auto-grant HA Manager permissions to admin: {e}")
        _logger.warning("  Please manually grant 'Home Assistant Manager' permissions via:")
        _logger.warning("  Settings > Users & Companies > Users > [Select User] > Administration tab")

    _logger.info("✓ Home Assistant WebSocket integration module installed successfully")
    _logger.info("=" * 60)

def uninstall_hook(env):
    """
    在模組卸載時執行的 Hook
    完整清理所有模組資料和配置
    """
    _logger.info("=" * 60)
    _logger.info("開始卸載 Home Assistant WebSocket integration")
    _logger.info("=" * 60)

    # 1. 停止 WebSocket 服務
    try:
        _logger.info("步驟 1/9: 停止所有 WebSocket 服務...")
        from odoo.addons.odoo_ha_addon.models.common.websocket_thread_manager import (
            stop_websocket_service, wait_for_released_claims,
        )
        # Phase 2: 不傳參數會停止所有資料庫的所有 HA 實例
        stop_websocket_service()
        # Another process may have the connection; it must not write any more
        wait_for_released_claims(env)
        _logger.info("✓ 所有 WebSocket 服務已停止")
    except Exception as e:
        _logger.error(f"✗ 停止 WebSocket 服務失敗: {e}")

    # 1.5. 關閉 ThreadPoolExecutor
    try:
        _logger.info("步驟 1.5/13: 關閉 ThreadPoolExecutor...")
        from odoo.addons.odoo_ha_addon.models.common.hass_websocket_service import shutdown_db_executor
        # Do not wait: this thread holds the lock of the registry, and the threads
        # of the executor may need it. They end once the uninstallation is done
        shutdown_db_executor(wait=False)
        _logger.info("✓ ThreadPoolExecutor 已關閉")
    except Exception as e:
        _logger.warning(f"✗ 關閉 ThreadPoolExecutor 失敗: {e}")

    # What the service has just written is not in the snapshot of this transaction,
    # and PostgreSQL would refuse to delete it. Nothing was changed here so far
    env.cr.commit()

    # 2. 清理 WebSocket 請求佇列
    try:
        _logger.info("步驟 2/9: 清理 WebSocket 請求佇列...")
        queue_records = env['ha.ws.request.queue'].search([])
        queue_count = len(queue_records)
        queue_records.unlink()
        _logger.info(f"✓ 已刪除 {queue_count} 筆 WebSocket 請求佇列記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理請求佇列失敗: {e}")

    # 3. 清理歷史資料
    try:
        _logger.info("步驟 3/9: 清理 Home Assistant 歷史資料...")
        history_records = env['ha.entity.history'].search([])
        history_count = len(history_records)
        history_records.unlink()
        _logger.info(f"✓ 已刪除 {history_count} 筆歷史記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理歷史資料失敗: {e}")

    # 4. 清理實體群組標籤 (需在群組之前刪除)
    try:
        _logger.info("步驟 4/13: 清理 Home Assistant 實體群組標籤...")
        tag_records = env['ha.entity.group.tag'].search([])
        tag_count = len(tag_records)
        tag_records.unlink()
        _logger.info(f"✓ 已刪除 {tag_count} 筆實體群組標籤記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理實體群組標籤失敗: {e}")

    # 5. 清理實體標籤 (需在實體之前刪除)
    try:
        _logger.info("步驟 5/13: 清理 Home Assistant 實體標籤...")
        entity_tag_records = env['ha.entity.tag'].search([])
        entity_tag_count = len(entity_tag_records)
        entity_tag_records.unlink()
        _logger.info(f"✓ 已刪除 {entity_tag_count} 筆實體標籤記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理實體標籤失敗: {e}")

    # 6. 清理實體群組 (需在實體之前刪除)
    try:
        _logger.info("步驟 6/13: 清理 Home Assistant 實體群組...")
        group_records = env['ha.entity.group'].search([])
        group_count = len(group_records)
        group_records.unlink()
        _logger.info(f"✓ 已刪除 {group_count} 筆實體群組記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理實體群組失敗: {e}")

    # 7. 清理實體資料
    try:
        _logger.info("步驟 7/13: 清理 Home Assistant 實體資料...")
        entity_records = env['ha.entity'].search([])
        entity_count = len(entity_records)
        entity_records.unlink()
        _logger.info(f"✓ 已刪除 {entity_count} 筆實體記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理實體資料失敗: {e}")

    # 8. 清理裝置資料 (需在區域之前刪除，因為裝置參照區域)
    try:
        _logger.info("步驟 8/13: 清理 Home Assistant 裝置資料...")
        device_records = env['ha.device'].search([])
        device_count = len(device_records)
        device_records.unlink()
        _logger.info(f"✓ 已刪除 {device_count} 筆裝置記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理裝置資料失敗: {e}")

    # 9. 清理區域資料
    try:
        _logger.info("步驟 9/13: 清理 Home Assistant 區域資料...")
        area_records = env['ha.area'].search([])
        area_count = len(area_records)
        # 使用 from_ha_sync=True 防止同步刪除 HA 端資料
        area_records.with_context(from_ha_sync=True).unlink()
        _logger.info(f"✓ 已刪除 {area_count} 筆區域記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理區域資料失敗: {e}")

    # 10. 清理標籤資料 (在裝置和區域之後刪除)
    try:
        _logger.info("步驟 10/13: 清理 Home Assistant 標籤資料...")
        label_records = env['ha.label'].search([])
        label_count = len(label_records)
        # 使用 from_ha_sync=True 防止同步刪除 HA 端資料
        label_records.with_context(from_ha_sync=True).unlink()
        _logger.info(f"✓ 已刪除 {label_count} 筆標籤記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理標籤資料失敗: {e}")

    # 11. 清理即時更新記錄
    try:
        _logger.info("步驟 11/13: 清理 Home Assistant 即時更新記錄...")
        realtime_records = env['ha.realtime.update'].search([])
        realtime_count = len(realtime_records)
        realtime_records.unlink()
        _logger.info(f"✓ 已刪除 {realtime_count} 筆即時更新記錄")
    except Exception as e:
        _logger.warning(f"✗ 清理即時更新記錄失敗: {e}")

    # 12. 清理 HA 實例 (最後刪除，因為其他表都依賴它)
    try:
        _logger.info("步驟 12/13: 清理 Home Assistant 實例...")
        instance_records = env['ha.instance'].search([])
        instance_count = len(instance_records)
        if instance_count > 0:
            for instance in instance_records:
                _logger.info(f"  - 刪除實例: {instance.name} (ID: {instance.id})")
            instance_records.unlink()
            _logger.info(f"✓ 已刪除 {instance_count} 個 HA 實例")
        else:
            _logger.info("✓ 沒有需要清理的 HA 實例")
    except Exception as e:
        _logger.warning(f"✗ 清理 HA 實例失敗: {e}")

    # 13. 清理配置參數（清理所有 odoo_ha_addon. 開頭的參數）
    try:
        _logger.info("步驟 13/13: 清理配置參數...")
        params = env['ir.config_parameter'].search([('key', '=like', 'odoo_ha_addon.%')])
        param_count = len(params)
        if param_count > 0:
            for param in params:
                _logger.info(f"  - 刪除配置參數: {param.key}")
            params.unlink()
            _logger.info(f"✓ 已刪除 {param_count} 個配置參數")
        else:
            _logger.info("✓ 沒有需要清理的配置參數")
    except Exception as e:
        _logger.warning(f"✗ 清理配置參數失敗: {e}")

    _logger.info("=" * 60)
    _logger.info("✓ Home Assistant WebSocket integration 卸載完成")
    _logger.info("=" * 60)


def _module_state(db_name):
    """
    以純 SQL 查詢資料庫的模組狀態，不載入 registry。

    Returns:
        tuple: (installed, busy)
            - installed: 本模組在該資料庫已安裝
            - busy: 該資料庫有模組正在（或等待）安裝、升級、移除
    """
    import odoo

    with odoo.sql_db.db_connect(db_name).cursor() as cr:
        # 安裝中的行程可能鎖住資料表，不要跟著等
        cr.execute("SET LOCAL lock_timeout = '2s'")
        if not odoo.tools.sql.table_exists(cr, 'ir_module_module'):
            return False, False
        # 狀態變更在 commit 前看不到，但寫入 ir_module_module 的鎖看得到。
        # ShareUpdateExclusiveLock 是 (auto)vacuum 與 ANALYZE 的鎖，不是安裝
        cr.execute("""
            SELECT EXISTS (SELECT 1 FROM pg_locks
                            WHERE database = (SELECT oid FROM pg_database WHERE datname = current_database())
                              AND relation = 'ir_module_module'::regclass
                              AND mode NOT IN ('AccessShareLock', 'RowShareLock', 'ShareUpdateExclusiveLock')
                              AND pid != pg_backend_pid())
        """)
        if cr.fetchone()[0]:
            return False, True
        cr.execute("""
            SELECT COALESCE(bool_or(name = 'odoo_ha_addon' AND state = 'installed'), false),
                   COALESCE(bool_or(state IN ('to install', 'to upgrade', 'to remove')), false)
              FROM ir_module_module
        """, log_exceptions=False)
        return cr.fetchone()


def post_load_hook():
    """
    本模組的程式第一次載入 Odoo 行程時執行的 Hook（每個行程一次）
    檢查 Python 依賴，並為「其他」資料庫啟動 WebSocket 背景執行緒

    正在載入的資料庫此時還沒有 ha.* 模型，由每分鐘的排程
    cron_websocket_service_monitor 啟動。排程在多行程模式（workers > 0）會輪詢
    -d / db_name 的資料庫（沒有設定則為全部），但在執行緒模式只輪詢已載入 registry
    的資料庫，所以這個 hook 仍要載入其他已安裝本模組的資料庫，否則要等到有人連線，
    它們的服務才會啟動。

    安裝或升級期間不可載入其他資料庫：-i / -u 對整個行程有效，巢狀載入會連帶
    升級那些資料庫，並清掉外層的 -i / -u 設定；同時操作兩個資料庫的行程會互相衝突
    （SerializationFailure）。此時略過，而且這個行程不會再補做：執行緒模式下，
    其他資料庫的服務要等到該資料庫第一次有人連線（載入 registry）後才由排程啟動；
    workers > 0 時由排程行程啟動，不必等人連線，但它只處理 -d / db_name 列出的資料庫
    （沒有設定才是全部），其餘的要等沒有 -i / -u 的重新啟動，那時會照常全部啟動。
    """
    # 每次重啟都檢查 Python 依賴（缺少時只記錄錯誤並略過啟動，不在執行期安裝）
    if not _check_python_dependencies(raise_on_missing=False):
        return

    try:
        import odoo
        from odoo import api, SUPERUSER_ID
        from odoo.addons.odoo_ha_addon.models.common.websocket_thread_manager import start_websocket_service

        Registry = odoo.modules.registry.Registry

        # 正在載入、觸發這個 hook 的資料庫（以 --load 載入模組時沒有）
        loading = [name for name, registry in Registry.registries.d.items() if not registry.ready]
        if (
            odoo.tools.config['init'] or odoo.tools.config['update']
            or any(_module_state(name)[1] for name in loading)
        ):
            _logger.info(
                "Modules are being installed or upgraded: the WebSocket services of other databases are not started now. "
                "They start when their database is first accessed or, with workers > 0, from the scheduled job if it "
                "handles that database (-d / db_name); a restart without -i / -u starts them all"
            )
            return

        # 為其他資料庫啟動 WebSocket 服務
        for db_name in odoo.service.db.list_dbs(True):
            if db_name in loading:
                continue
            try:
                installed, busy = _module_state(db_name)
                if busy or not installed:
                    _logger.debug("Skipping database %s (installed: %s, busy: %s)", db_name, installed, busy)
                    continue

                with Registry(db_name).cursor() as cr:
                    env = api.Environment(cr, SUPERUSER_ID, {})

                    # sudo: 系統啟動時無使用者上下文，需要存取所有實例
                    instance_count = env['ha.instance'].sudo().search_count([('active', '=', True)])
                    if instance_count == 0:
                        _logger.info("No active HA instances found in database %s, skipping", db_name)
                        continue

                    # 不傳 instance_id 參數，會啟動所有 active=True 的實例
                    start_websocket_service(env)
                    _logger.info("✓ WebSocket services started for %s instance(s) in database %s", instance_count, db_name)

            except Exception as e:
                _logger.error(f"Failed to start WebSocket service for database {db_name}: {e}")

    except Exception as e:
        _logger.error(f"Error in post_load_hook: {e}", exc_info=True)
