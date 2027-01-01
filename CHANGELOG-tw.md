# 變更日誌

所有此專案的重要變更都會記錄在此文件中。

此格式基於 [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)，
此專案遵循 [語義化版本](https://semver.org/spec/v2.0.0.html)。

## [Unreleased]

## [18.0.7.21] - 2027-01-02

### 變更

- 升級後，以「可控制」分享的裝置會先只能檢視，直到第一次連上 Home Assistant 並取得實體類別為止。單獨分享實體或分享實體群組不受影響
- 以「可控制」分享整個裝置時，其中的閥門（水閥、瓦斯閥）也只能檢視。需要開放操作時，請單獨分享該閥門，或放入實體群組分享

## [18.0.7.20] - 2027-01-02

### 變更

- 裝置分享也包含該裝置底下實體的頁面與留言。實體移到別的裝置後，這項存取即結束

## [18.0.7.19] - 2027-01-02

### 變更

- 以「可控制」分享整個裝置時，警報控制面板，以及類型（`device_class`）為車庫門、大門或門的遮蔽類實體也只能檢視。窗簾、百葉窗與沒有類型的遮蔽類實體仍可操作，閥門與警報器也是

### 修正

- 無法從 Home Assistant 取得或儲存實體類別時，一分鐘後會再試一次，不必等到下次連線
- 取得全部類別的期間若有實體的類別改變，會保留新的類別

## [18.0.7.18] - 2027-01-02

### 新增

- 分享視窗會列出使用者可操作的實體，以及只能檢視的實體

### 變更

- 以「可控制」分享整個裝置時，其中的門鎖、按鈕、更新，以及設定類與診斷類實體只能檢視。需要開放操作時，請單獨分享該門鎖、按鈕或設定（或放入實體群組分享）。已經存在的裝置分享也適用。類別會在下次連線時由 Home Assistant 取得
- 狀態未知的實體恢復可操作；只有裝置無法使用時才停用操作
- 沒有目前數值時停用加減按鈕，例如關機中的冷氣沒有目標溫度；先前會從 0 開始計算。仍可直接輸入數值
- 實體群組設定：檢查清單後若再更改選擇，需要重新檢查

### 修正

- 實體卡片與實體表單上的按鈕和開關會送出操作；先前只有滑桿、選單與輸入欄有作用

## [18.0.7.17] - 2027-01-02

### 變更

- 超出裝置上下限的數值與目標溫度不再送出，改為顯示可用範圍
- 裝置無法使用或狀態未知時，停用操作按鈕、滑桿與輸入欄。按鈕、場景、文字與日期在還沒有狀態時仍可使用
- 歷史畫面沒有資料時會說明原因：紀錄沒有開啟與開啟的位置，或沒有符合篩選條件的資料
- 判斷資料過期的分鐘數（`odoo_ha_addon.ha_stale_after_minutes`）至少為心跳間隔的四倍，沒有變化的 Home Assistant 不會被誤標為過期

### 修正

- 數值實體與目標溫度可輸入負數與 1e3 這類寫法；先前輸入 -18 會送出 18。只輸入負號就離開時，恢復顯示目前的數值
- Home Assistant 回報新數值後，滑桿與輸入欄立即跟隨實體狀態；回報的是其他數值時，在操作後 3.5 秒顯示
- Portal：操作期間收到的新狀態，在操作失敗時不再遺失
- Home Assistant 拒絕傳送狀態變更時，即使連線仍有回應，一段時間後也會標示資料可能過期
- 多個實例有相同 ID 的實體時，實體卡片只跟隨所屬實例的狀態

## [18.0.7.16] - 2027-01-02

### 修正

- 從 Home Assistant 取得歷史資料時，不再偶爾漏掉第一批資料（先前會顯示成沒有歷史）

## [18.0.7.15] - 2027-01-02

### 新增

- 引導建立實體群組，可從儀表板（「建立實體群組」）與實體群組列表開啟：選擇使用者、裝置與實體，檢查完整清單後再確認。不會預先選取任何人或裝置。沒有 Home Assistant 使用者權限的人，由有權管理存取權限的人確認時會一併給予
- 數值實體在滑桿旁新增輸入欄，可輸入精確數值
- 實體卡片顯示狀態的上次更新時間；Portal 在狀態旁顯示單位

### 修正

- Portal：數值實體的加減按鈕可正常使用
- 滑桿在操作後會保留新數值 3.5 秒；先前的操作不再讓拖動中的滑桿跳回舊值。加減按鈕依步進值精確計算（0.3，不是 0.30000000000000004）
- 目標溫度與濕度使用裝置的步進值與上下限，色溫可設定任一數值；清空溫度時不再送出 0

## [18.0.7.14] - 2027-01-02

### 新增

- 畫面會顯示資料新舊，與連線狀態分開判斷：超過 5 分鐘沒有收到資料時，儀表板、設定、實例列表與 Portal 顯示「資料可能過期，最後更新於 …」。可用系統參數 `odoo_ha_addon.ha_stale_after_minutes` 調整分鐘數（最少 2）。其他模組可使用 `ha.instance` 與 `ha.entity` 的 `data_freshness`、`data_updated_at`，或 `ha.instance.get_data_freshness()`
- 儀表板沒有內容時會說明原因：沒有 Home Assistant 權限、沒有實例、沒有實體群組。HA 管理員會看到「建立實體群組」按鈕

### 變更

- 沒有 Supervisor 的 Home Assistant（容器版安裝）：硬體卡片與網路介面區塊直接隱藏，不再顯示說明。其他錯誤照常顯示
- 分區的實體數量與實體列表，包含跟隨裝置分區的實體

### 修正

- 第一次同步就會設定實體的分區、裝置與標籤；先前要等到之後的同步，期間都顯示為「未分區」。之後新增的裝置也會一併取得
- 在實體卡片上操作時，會送到該實體所屬的實例，而不是上次選擇的實例
- Portal：操作後不必重新整理頁面就會顯示新狀態
- 儀表板、裝置卡片與 Portal 的時間使用瀏覽器的時區；歷史記錄一律以 UTC 查詢，不受 Home Assistant 伺服器時區影響
- 21.400000000000002 這類數字顯示為 21.4；儲存的狀態不變
- 裝置儀表板有部分文字先前無法翻譯

## [18.0.7.13] - 2027-01-02

### 變更

- 沒有指定授權使用者的實體群組，只有 HA 管理員看得到；列表、實體、歷史記錄、即時更新與控制都一致。先前 HA 使用者在列表看得到群組，卻打不開裡面的實體。**升級後，請把使用者加入要給他們使用的群組**
- 封存實體群組或實例後，所有地方立即生效；HA 使用者不再看到已封存的實例
- 連線設定（API URL、WebSocket URL、裝置的設定網址）與連線測試限 HA 管理員使用；其他人看得到實例的名稱與狀態
- Portal 分享裝置時，裝置頁面上的實體依照該分享的權限使用；同一個實體有多個分享時，以最高的權限為準

### 修正

- 錯誤訊息改為白話句子（例如「Home Assistant 沒有及時回應，請再試一次。」），不再顯示技術內容；詳細內容記錄在伺服器日誌
- 不是 HA 管理員的系統管理員，可以正常開啟與儲存 Odoo 設定
- 使用者失去上次所選實例的存取權限後，會改用其他可用的實例，不再出現錯誤

## [18.0.7.12] - 2026-12-29

### 修正

- 移除模組時，若另一個 Odoo 行程（`workers` 大於 0，或第二台伺服器）剛好在重啟或結束 WebSocket 服務，不會再留下系統參數。這時重啟會顯示「模組正在移除」。移除失敗時設定都會保留，之後可以照常重啟

## [18.0.7.11] - 2026-12-28

### 修正

- 儀表板的 WebSocket 狀態：服務連線中時，「最後更新」改以中文顯示「連線中」，先前是英文 Connecting

## [18.0.7.10] - 2026-12-28

### 修正

- 存取令牌無效或被撤銷時，Odoo 不再一直重複登入 Home Assistant（先前約每 5 分鐘 5 次，永不停止）。現在每次被拒絕後等待的時間會逐次拉長：5 分鐘、15 分鐘、1 小時、3 小時，最長 6 小時。更改 API URL 或存取令牌，或按「重啟 WebSocket」，都會立即重新連線。同步狀態與歷史記錄的排程也不再用這個令牌呼叫 REST API；先前每分鐘都會送出，而且每個啟用歷史記錄的實體各一次
- Odoo 有多個行程（`workers` 大於 0）時，每個實例只會有一條連線。先前可能同時有兩條，歷史記錄會寫入兩次。負責的行程結束或當掉時，由其他行程接手
- 連線在別的行程時，「重啟 WebSocket」也有效；重啟約需 1 秒，先前要 10 秒以上
- 每次連線或重新連線後會取得一次目前的狀態，斷線期間有變化的實體不再停在舊狀態
- 重啟服務時，還沒寫入的事件不再遺失；名稱、分區或標籤的同步若被中斷，會在重新連線後補上
- 名稱、分區、標籤、裝置關聯與刪除的同步，若因同一筆資料正被別的動作修改而遭 PostgreSQL 拒絕，會和狀態一樣重新寫入
- 服務在等待下次嘗試時，WebSocket 狀態不再顯示為已連線。實例表單與儀表板會說明沒有連線的原因，以及下次嘗試的時間
- 更改 API URL 或存取令牌後，約 1 秒內就會採用，先前要等 1 分鐘；實例封存後會關閉連線
- 大型安裝：Home Assistant 的回應超過 1 MiB（全部狀態或裝置）時，連線不再中斷
- 移除模組時，若 Home Assistant 的連線就在同一個 Odoo 行程（`workers = 0` 時一律如此），不再卡住；也不再因為服務（不論在哪個行程）還在寫入事件而移除失敗。現在會先結束連線，等待寫入的事件很多時約需 10 秒。之後不必重啟 Odoo 就能再次安裝
- 多位使用者幾乎同時按「重啟 WebSocket」時，都會看到重啟成功；先前只有一位成功，其他人等了 10 秒後看到「重啟失敗」，或得到資料庫錯誤

## [18.0.7.9] - 2026-12-28

### 修正

- 同一個實體幾乎同時收到多則事件時，不再漏掉狀態。先前這些事件同時寫入，PostgreSQL 只接受一筆、拒絕其餘（could not serialize access due to concurrent update），Odoo 可能停在舊狀態，歷史記錄也會缺漏。現在同一個實體的事件依收到的順序逐一寫入，不同實體仍同時進行
- 狀態寫入因為同一個實體正被別的動作修改（同步、使用者）而遭拒時，會重新寫入，最多共 5 次
- 單一實體累積許多待寫入事件時，不再拖住其他實體
- 連續失敗 5 次而放棄連線後，約 5 分鐘會自動重新連線 Home Assistant；先前要手動重啟服務或 Odoo 才會恢復
- 重啟 WebSocket 服務時，若舊連線較慢停止，不再變成兩條連線（會讓每則事件寫入兩次）

## [18.0.7.8] - 2026-12-28

### 修正

- 實體歷史記錄：「今天」「昨天」「最近 7 天」「最近 30 天」篩選改從使用者時區的午夜起算。先前從 UTC 00:00 起算，在台北是早上 8 點，在紐約是前一天晚上。已存成我的最愛的這些篩選仍是舊的起點，請重新儲存
- 實體歷史圖表：時間軸改顯示使用者當地時間，不再顯示 UTC，與清單一致；與 Odoo 網頁其他地方相同，以瀏覽器的時區為準。PostgreSQL 伺服器本身不是 UTC 時，數值型實體的時間也正確
- 「同步實體」（實例與設定頁）：Home Assistant 透過 WebSocket 與 REST API 都沒有傳回實體時，改為顯示失敗，且不更新「最後同步」時間；先前仍顯示「實體已同步」並更新時間。排程同步失敗時照舊只寫入日誌
- 設定頁的驗證訊息與連線測試的詳細結果可以翻譯，先前一律是英文
- 「同步註冊表」據實顯示結果。先前即使 Home Assistant 拒絕提供標籤、區域或裝置，仍顯示「註冊表已同步」，而且數字是 Odoo 裡的總數。現在顯示這次同步的筆數；只同步一部分時以警告列出失敗的項目，完全沒同步時顯示失敗。詳細原因只寫在伺服器日誌
- 「同步實體」與「同步歷史」只同步一部分時顯示警告（例如改走 REST API 時沒有區域、標籤與裝置），完全無法儲存時顯示失敗；一筆資料有問題不再讓其餘資料一起中斷
- 在 Odoo 儲存或刪除標籤、區域、裝置、實體時，若連不上 Home Assistant，會提醒 Home Assistant 沒有更新；先前只寫在伺服器日誌
- 「重啟 WebSocket」與手動啟動 WebSocket 服務：實例缺少 API URL 或存取令牌而沒有啟動時，改為顯示失敗。分享到期通知真的建立後，才標記為已通知
- 同步裝置或實體時在 Odoo 自動建立的區域，不再於 Home Assistant 重複建立一次
- 合併顯示的歷史圖表標題，以及圖表、控制元件與入口網站頁面上的狀態名稱（on、off、unavailable、unknown、heat 等）可以翻譯。儲存的值不變；後台清單與表單欄位仍顯示 Home Assistant 的原始值
- 實體歷史清單的英文標題由「Hisotry」更正為「History」
- 實體歷史圖表：第一次載入圖表函式庫期間切換合併／分開顯示或變更篩選，不再出現「Canvas is already in use」錯誤。過時的繪製與較晚才回來的舊查詢結果會略過；載入期間離開畫面也不會留下圖表
- 實體歷史圖表：篩選載入失敗時保留原有圖表並顯示通知，在搜尋框按 Enter 可重試，資料更新時也會重新載入。先前直到下一次成功變更篩選前，合併／分開按鈕與自動重畫都不會生效
- 開啟過實體歷史圖表後，Odoo 其他模組的圖表不再出現數字標籤；開啟過其他圖表後，時間軸的狀態名稱也不再消失
- 時間軸的區塊夠寬時，會在區塊內以使用者的語言顯示狀態名稱（先前從未顯示）；放不下時縮短，提示框仍顯示完整名稱
- 合併顯示的歷史圖表：沒有專屬圖表的實體類型（例如場景）先前只有空白折線圖。現在兩種顯示方式都改為：數值狀態畫折線、文字狀態畫時間軸，兩者都沒有時顯示「沒有可繪製成圖表的資料」。狀態是文字的感測器先前在兩種顯示方式都是空白折線圖，也一併修正
- 時間軸提示框的持續時間可以翻譯
- 「同步歷史」：每個實體都有幾筆記錄失敗、但其餘記錄已儲存時，改為顯示警告，不再顯示「歷史記錄同步失敗」。只是有記錄無法儲存時，不再建議檢查與 Home Assistant 的連線
- 「Home Assistant 未更新」的提醒：由程式或 API 變更而沒有指定語言時，也使用使用者的語言

## [18.0.7.7] - 2026-12-27

### 變更

- 繁體中文用詞統一：Label（與 Home Assistant 同步）為「標籤」、Tag（僅 Odoo）為「標記」、Instance 一律為「實例」、Device 一律為「裝置」、User 一律為「使用者」。放實體、裝置、區域的選單英文改為「Models」（資料模型），原本誤顯示為「型號」。升級時會更新既有資料庫裡的這些文字，您自行改過的文字不變

### 修正

- 同一台伺服器有多個資料庫：在一個資料庫安裝或升級時，不再載入同一資料庫使用者的其他資料庫（使用 `-u`／`-i` 時甚至會連帶升級它們），先前同時處理兩個資料庫會以 `SerializationFailure` 失敗。沒有安裝本模組的資料庫完全不再載入
- 因此，以 `-i`／`-u` 啟動的伺服器，啟動時不再啟動其他資料庫的 WebSocket 服務：執行緒模式下，要等到有人第一次連線該資料庫才會啟動；`workers` > 0 時由排程啟動，但只限 `-d`／`db_name` 列出的資料庫（沒有設定則為全部）。不帶 `-i`／`-u` 重新啟動則照舊全部啟動；當時若剛好在執行 (auto)vacuum 或 ANALYZE，不會被誤認為安裝中
- 入口網站的實體、群組、裝置頁，權限徽章改顯示可翻譯的文字（View／Control、檢視／控制），不再顯示儲存值 `view`／`control`
- 從標記、實體或實體群組開啟的清單會以使用者的語言顯示自己的標題（例如「客廳 - 標記」）；先前標題寫死為英文，網頁實際顯示的是清單的通用標題
- 同步實體或歷史記錄後的通知，以及設定頁的「未選擇實例」通知可以翻譯，先前一律是英文
- 後台不再於每一頁把類別的原始碼寫進瀏覽器主控台；其餘診斷訊息只在開發者模式出現

## [18.0.7.6] - 2026-12-27

### 變更

- 程式裡的原文全部改為英文，原本的中文移到 `i18n/zh_TW.po`：英文使用者在儀表板、入口網站頁面、欄位說明、群組說明與通知中不再看到中文，繁中使用者看到的文字不變
- 入口網站頁面會載入本模組的網頁翻譯（`models/ir_http.py`）
- 應用程式頁新增模組說明（英文與繁體中文）

### 修正

- 裝置卡片的繁體中文：與 Odoo 核心共用的詞改用專屬原文（上一首／下一首、在家／外出、感測器「正常」、風扇正轉／反轉等），卡片顯示正確的中文，也不影響 Odoo 本身的畫面

## [18.0.7.5] - 2026-12-27

### 修正

- 繁體中文：`i18n/odoo_ha_addon.pot` 過期，Odoo 因此丟掉 `i18n/zh_TW.po` 的大部分翻譯，繁中使用者看到英文。範本改為 Odoo 完整匯出，既有中文不變，補齊缺漏的翻譯，並加入模組名稱與摘要的翻譯

## [18.0.7.4] - 2026-11-24

### 修正

- 儀表板：Home Assistant 沒有 Supervisor 時（容器版安裝，例如 Docker 或 Kubernetes），硬體與網路資訊改顯示一行灰色說明，不再顯示紅色的「Unknown command.」錯誤和 Python 程式追蹤（`/odoo_ha_addon/hardware_info` 與 `/network_info` 改回 `error_type: supervisor_unavailable`）

### 安全性

- WebSocket 請求失敗時，回給瀏覽器的錯誤不再附上 Python 程式追蹤（伺服器的檔案路徑與程式碼），追蹤只寫進伺服器日誌；Home Assistant 回的錯誤代碼存在新欄位 `ha.ws.request.queue.error_code`

## [18.0.7.3] - 2026-11-24

### 安全性

- `ha.device`、`ha.device.tag`、`ha.label` 補上記錄規則：HA User 只能看到含有自己群組實體的裝置，以及自己群組所屬實例的標籤；`/odoo_ha_addon/area_dashboard_data` 要求實例必須看得到
- 不再把 Home Assistant 的完整狀態與歷史寫進日誌（含攝影機權杖與座標），只記錄筆數
- 成員全部封存的實體群組，在即時 bus 上維持私有（先前會變成對所有 HA User 公開）
- HA 實例或分享的群組封存後，入口網站分享不再有任何權限（頁面、控制、即時 bus）
- `ha.entity.share`、`ha.entity.history` 與 `res.config.settings` 的 HA 欄位，`onchange` 需要建立／寫入權限（先前入口網站帳號可用編號讀到實例網址、名稱與實體名稱）

## [18.0.7.2] - 2026-11-07

### 安全性

- 入口網站：對 `update` 實體的控制分享不再能執行 `install`／`skip`，韌體與核心更新一律限 HA 管理員
- `/odoo_ha_addon/ha_urls`（HA 內部／外部／Nabu Casa 雲端網址）限 HA 管理員；其他使用者收到標準「需要管理員權限」錯誤，且不會向 HA 查詢
- `/odoo_ha_addon/websocket_status` 不再對非管理員回傳實例 API 網址與是否有 token（改回 `url_hidden: true`，儀表板顯示替代文字）
- 實體、實體群組、裝置的 `action_share` 限 HA 管理員（分享精靈原本就只有管理員能用）

### 修正

- 分享精靈：「必須且只能有一個分享對象」的檢查在完全沒給對象時也會執行；先前沒有對象的精靈會被接受，`action_share` 可能改寫所選使用者另一筆無關的既有分享
- 舊網址 `/portal/entity/<id>` 轉址改用與實體頁相同的存取規則（直接分享或群組分享）
- 測試改為 Odoo 18 入口網站現況（舊網址轉到 `/my/ha`、OWL 控制元件、`/my/ha` 首頁文字）與以使用者為對象的分享精靈；移除 `assertRaises` 的例外 tuple

## [18.0.7.1] - 2026-11-07

### 安全性

- 移除 `ha.ws.request.queue` 的全域（無群組）存取權；內部 WebSocket 請求佇列只開放給 `base.group_system`（更新時由 migration 刪除舊列）
- 即時 bus 通知只送給有權限的使用者（HA Manager、包含該 entity 的 entity group 成員、公開群組＝所有 HA User、對該 entity／其群組／其裝置有未過期分享的使用者）；實例通知限縮到該實例；實例切換／降級通知只送給觸發的使用者。`notify_*` 改為私有方法
- `/odoo_ha_addon/websocket_restart` 需要 HA Manager、正整數且 ir.rule 可見的實例 ID，不再能重啟全部實例；`/odoo_ha_addon/areas` 套用 ir.rule，只有 Manager 會觸發完整同步
- `/odoo_ha_addon/call_service`：HA User 有 domain/service 白名單（禁止 `homeassistant`、`hassio`、`shell_command`、`script`、`automation` 等），每個 `entity_id` 必須是呼叫者在同一實例可見且 domain 相符的 entity，丟棄 target selector（`area_id`、`device_id`、`floor_id`、`label_id`、`target`）與未知參數，數值必須為有限數
- Glances 端點只回傳呼叫者可見的 entity；`hardware_info`／`network_info` 需要 HA Manager；`entity_related` 檢查 entity 可見性
- `ha.entity.group`／`ha.entity.group.tag` 對 HA User 改為唯讀（由 Manager 管理）；群組變更時清除規則快取，授權與撤銷立即生效
- Portal 控制要求 service domain 與 entity domain 相同、URL 實例相符，並移除 target selector 與未知參數
- `ha.entity.share` 只能讀取自己的分享紀錄（Manager 可看全部）
- 啟停 WebSocket 服務、完整同步、呼叫 HA service 的模型方法需要 HA Manager（或系統環境）
- 不再於執行期 `pip install`：`websockets` 改以 `external_dependencies` 宣告
- 不再記錄 token 前綴與完整 `service_data`
- 分享撤銷或到期時重設分享目標的 portal access token

## [18.0.6.2] - 2026-01-21

### 新增功能

#### Portal 增強

- 新增 Portal 麵包屑導航，提升使用者導向
- 新增 PortalLiveStatus 元件，於側邊欄即時顯示狀態
- 在實體表單檢視中新增實體控制面板

#### 實體表單檢視

- 新增響應式佈局支援，改善行動裝置體驗
- 修正實體表單檢視中的屬性解析

### 修復

#### Portal

- 修正 portal 實體網格溢出問題，統一卡片最小寬度（150px）
- 新增群組分享的存取檢查備援機制（修正透過群組分享存取時的權限問題）
- 修正 portal 實體控制回應處理器中的屬性路徑

### 變更

#### UI 重構

- 簡化實體控制器 UI 以符合 portal 風格
- 簡化 portal 實體控制器 UI 結構
- 從 PortalEntityInfo 移除未使用的 LiveStatusCard 子範本
- 移除冗餘元素以簡化群組標頭 UI

### 文件

- 新增分享功能使用指南（含截圖說明）

## [18.0.6.1] - 2026-01-18

### 變更

#### 分享機制遷移（Token-Based 改為 User-Based）

- 將 Token 驗證的 Portal 存取改為使用者驗證（`auth='user'`）
- Portal 路由現在需要 Odoo 登入，未登入使用者將被導向登入頁面
- 新增 `/my/ha` 頁面讓使用者查看所有被分享的實體和群組
- 基於實例的導航：`/my/ha/<instance_id>` 顯示各 HA 實例的實體/群組

### 新增功能

#### ha.entity.share 模型

- 新增 `ha.entity.share` 模型，用於追蹤實體/群組與使用者之間的分享關係
- SQL 約束：實體/群組互斥、使用者組合唯一性
- 計算欄位：`ha_instance_id`、`is_expired`、`display_name`
- 支援 `is_expired` 欄位的搜尋功能與適當的 domain 過濾
- 輔助方法：`get_shares_for_user()`、`get_shared_entities_for_user()`、`get_shared_groups_for_user()`

#### 分享精靈（ha.entity.share.wizard）

- 新增精靈支援多使用者批次建立/更新分享
- 依據上下文自動填入預設值（從實體/群組表單檢視）
- 權限等級選擇：僅檢視或可控制
- 可選的過期時間設定
- 重複處理：更新現有分享而非建立重複記錄
- 顯示現有分享數量和使用者清單

#### 基於權限的存取控制

- 兩種權限等級：`view`（唯讀）和 `control`（可操作裝置）
- 檢視權限顯示實體狀態但隱藏控制介面
- 控制權限可透過 `/portal/call-service` 端點操作裝置
- 對控制操作進行 domain 和 service 白名單驗證

#### 過期管理

- 分享的可選過期時間
- 排程任務：`_cron_check_expiring_shares()` - 過期前 7 天通知分享建立者
- 排程任務：`_cron_cleanup_expired_shares()` - 移除過期超過 30 天的分享
- 過期的分享會自動從存取檢查中排除

#### Portal /my/ha 整合

- `/my/ha` 路由顯示當前使用者擁有分享的所有 HA 實例
- `/my/ha/<instance_id>` 路由以分頁顯示實體/群組
- 每個實例的實體數量和群組數量
- 權限徽章顯示（檢視/控制）
- 無分享時顯示空狀態訊息

#### UI 增強

- 新增滑桿進度指示器樣式，適用於亮度、風扇速度和窗簾位置控制

### 修復

#### 分享精靈 UI

- 移除分享精靈警示的群組包裝器，修復 UI 佈局問題

#### 權限系統

- 當實體群組 `user_ids` 變更時清除 ir.rule 快取，確保權限即時更新
- 使用 `registry.clear_cache()` 取代已棄用的 `model.clear_caches()`，相容 Odoo 18

#### Portal

- 防止 portal 實體控制器在雙欄佈局中溢出
- 新增 portal 範本的繁體中文翻譯
- 對齊 portal HA 卡片與標準 Odoo portal 分類結構

#### 排程任務

- 移除 cron.xml 中已棄用的 `numbercall` 欄位，相容 Odoo 18

### 移除

#### Portal Token 機制（已棄用）

- 從 `ha.entity` 和 `ha.entity.group` 模型移除 `portal.mixin` 繼承
- 移除 `action_share_portal` 方法和「透過連結分享」按鈕
- 刪除過時的 `test_portal_mixin.py` 測試檔案
- Token 驗證存取已完全由使用者驗證取代

### 安全性

- 所有 Portal 路由使用 `auth='user'` 要求 Odoo 登入
- 透過 `ha.entity.share` 記錄控制存取（無法透過 URL 操作繞過）
- 欄位白名單（`PORTAL_ENTITY_FIELDS`、`PORTAL_GROUP_FIELDS`）防止敏感資料曝露
- `sudo()` 僅用於讀取操作，不用於寫入
- 服務白名單（`PORTAL_CONTROL_SERVICES`）限制允許的控制操作
- 過期的分享會自動拒絕存取
- 新增 ir.rule 權限變更的安全性測試

## [18.0.6.0] - 2025-01-10

### 新增功能

#### Portal 分享（Token 驗證存取）

- `ha.entity` 和 `ha.entity.group` 模型支援 portal mixin
- 實體與群組表單檢視新增分享按鈕，支援 token 產生
- Portal 控制器支援 HMAC token 驗證（防止計時攻擊）
- 實體與群組分享頁面的 Portal QWeb 範本
- 輪詢優化，支援頁面可見度控制與視覺回饋
- Portal 實體控制，支援 switch/light/fan/cover/climate/automation/scene/script 領域
- 統一的 Portal call-service API，透過 JSON-RPC（`/portal/entity/<id>/call-service`）
- PortalEntityInfo 與 PortalGroupInfo OWL 元件
- Portal 群組實體以響應式卡片網格佈局顯示
- Header-based token 驗證（`X-Portal-Token`）

#### Portal UI 重新設計（IoT 風格介面）

- CSS 自訂屬性主題系統，支援明/暗模式
- IoT 切換開關樣式，用於二元控制
- 數值滑桿樣式，用於亮度/速度/位置控制
- 感測器顯示樣式，用於數值與二元感測器
- 狀態變更動畫，支援減少動態效果（無障礙功能）
- 響應式斷點與觸控目標優化
- 符合 WCAG AA 標準的顏色對比度（綠色按鈕 5.48:1）

#### 歷史同步效能

- 平行歷史同步，支援可配置的最大 workers 數量
- 過期訂閱清理機制
- 批次訂閱有效性檢查（單一資料庫查詢優化）

#### 實例資料管理

- 擴展實例資料清除範圍，包含裝置、標籤與實體標籤
- 新增 Sync Registry 按鈕，按順序同步 Labels、Areas 與 Devices

#### 測試

- 實體控制器元件的 Playwright E2E 測試
- E2E 測試配置（`tests/e2e_tests/e2e_config.yaml`）

### 變更

#### Portal 架構

- 統一 portal token 處理與存取驗證
- fetchState 遷移至 JSON-RPC（移除已棄用的 HTTP 端點）
- call-service 端點中將 `entity_id` 重新命名為 `record_id` 以提升清晰度
- 移除已棄用的 `portal_entity_control` 端點

#### 實體控制器重構

- 將共用實體控制邏輯提取為可重用 hooks（`useEntityControl`）
- 使用 `buildActionsFromConfig` 輔助函式統一 action 建構
- 統一實體控制器 action 命名慣例
- Portal 實體控制器使用宣告式 `owl-component` 標籤

#### UI/UX

- 停用自動暗色模式，預設使用淺色主題
- Portal 範本翻譯為繁體中文

### 修復

- 防止卸載 addon 時誤刪 HA 資料
- CSS `max()` 搭配 `env()` 的 SASS 編譯器相容性處理
- Portal 服務中 JSON-RPC 回應包裝器處理
- Portal API 呼叫使用 Odoo record ID（原本誤用 HA entity_id）
- 並行存取時 subscription 清理的 KeyError 問題
- 平行歷史同步任務的逾時處理

### 文件

- CLAUDE.md 新增 portal 分享功能文件
- E2E 測試章節更新為使用 Playwright MCP
- 新增 portal UI 測試指南與範例測試連結
- 格式化 share_entities PRD markdown 表格
- 說明清除實例資料只影響 Odoo，不影響 Home Assistant

## [18.0.5.0] - 2025-12-03

### 新增功能

#### Glances 儀表板整合

- 新增 Glances 裝置探索與實體取得的後端 API
  - `/glances_devices`：透過 config/device_registry/list 取得裝置
  - `/glances_device_entities`：取得裝置實體及其狀態
- 新增 GlancesBlock 元件，在 HA Info 頁面顯示裝置卡片
- 新增 GlancesDeviceDashboard 動作，用於詳細實體檢視
  - 依類型分組實體（CPU、記憶體、磁碟、網路等）
  - 根據數值顯示顏色編碼狀態指示器
- ha_data_service 擴充 `getGlancesDevices`/`getGlancesDeviceEntities` 方法

#### 即時更新

- Glances 儀表板的事件驅動快取失效機制
- 訂閱 Home Assistant 的 `device_registry_updated` WebSocket 事件
- 裝置新增或移除時自動清除 Glances 快取

### 變更

#### 程式碼品質

- 將計時器間隔提取至 `constants.js` 以提升可維護性
- 將魔術數字（30000ms、300000ms 等）集中至單一常數檔案

#### 清理

- 移除死碼：未使用的通知方法（`_notify_entity_update`、`_notify_ha_websocket_status`、`notify_entity_update`）

### 文件

- 更新文件以反映實際實作
- 修正文件中 TransientModel → Model with bus.listener.mixin
- 將範例中的 `notify_entity_update` 替換為 `notify_entity_state_change`
- 更新 5 個文件中的方法清單與程式碼範例

## [18.0.4.2] - 2025-11-27

### 新增功能

#### 多實例支援

- POS 風格設定頁面，用於 HA 實例配置
- 基於群組的權限系統，支援明確授權
- 實例資料清除精靈，支援多語系
- 實例同步時間戳追蹤
- 在實體清單檢視中顯示 `ha_instance_id` 欄位
- 從儀表板直接開啟新增 HA 實例的彈出表單

#### 國際化

- 完整的多語系支援，含繁體中文翻譯
- 全模組多語言支援

#### 安裝與相依套件

- 在 `pre_init_hook` 中自動安裝 Python 相依套件
- 支援 Debian/Ubuntu pip 安裝的 `--break-system-packages` 參數
- websockets 套件改用延遲載入以支援自動安裝

### 修復

#### 無障礙

- 標準化 ARIA alert 角色以符合無障礙規範

#### 權限與安全

- 使用正確的 Odoo API 進行權限檢查
- 新增實例建立彈出視窗的錯誤處理與權限檢查
- 安裝時自動授予管理員 HA Manager 權限
- 防止 API token 在除錯日誌中曝露

#### 安裝

- 移除 `external_dependencies` 以支援 `pre_init_hook` 自動安裝

#### 資料完整性

- 為不應複製的欄位加入 `copy=False`
- 移除 `entity_count` 和 `area_count` 的錯誤 `@api.depends`
- 修正測試中 `get_websocket_client` 的 mock patch 路徑

#### UI/UX

- 將必填欄位改為條件式以允許新增實例按鈕
- 移除彈出表單的自訂 footer，改用預設儲存行為
- 解決 fa icons 和 alerts 的檢視驗證警告
- 新增簡化的新增 HA 實例彈出表單

### 變更

#### 架構

- 移除 `is_default` 欄位，改採基於權限的實例選擇機制
- 以實例儀表板入口頁面取代系統匣切換器
- 提取 `HACurrentInstanceFilterMixin` 以減少程式碼重複
- 將選單定義整合至 `dashboard_menu.xml`
- 使用 related fields 簡化 HA 實例欄位對應

#### 效能

- 恢復 `get_areas` 中的 `cr.commit()` 以改善並行處理
- 將指紋更新延遲至儲存動作，而非測試連線時

#### 程式碼品質

- 改善交易管理與國際化
- 將 logger 移至模組層級
- 改善全域設定的視覺區隔

### 文件

- 重新組織文件結構
- 重構 CLAUDE.md 並拆分為模組化文件
- 新增 `sudo()` 使用說明，供安全稽核參考
- 更新文件以反映 `is_default` 欄位移除
- 更新架構圖以反映實際實作
- 更新自動安裝 hooks 與疑難排解文件

### 測試

- 新增 `get_areas` 與區域同步功能的單元測試

## [18.0.2.2] - 2025-10-28

### 修復

- 移除 HA Info 儀表板的 Layout 元件依賴，改善 ir.actions.client 相容性
- 移除實體屬性檢視中 ACE 編輯器的 JSON 模式配置

## [18.0.2.1] - 2025-10-28

### 新增功能

#### 實體控制器

- Cover（窗簾/捲簾）實體控制器，支援即時屬性同步（位置、傾斜角度）
- Fan（風扇）實體控制器，支援即時屬性同步（速度、方向）
- Automation（自動化）實體控制器支援
- Scene（場景）實體控制器支援
- Script（腳本）實體控制器支援

#### 儀表板功能

- 網路資訊儀表板，支援 fullWidth 版面配置
- 在網路儀表板中顯示 Home Assistant 共享 URL

### 修復

- 修復實體控制器按鈕的事件冒泡問題，避免不必要的表單檢視導航
- 改善儀表板滾動行為，正確整合 Odoo Layout
- 修復區域儀表板中的 PostgreSQL 序列化衝突，加入重試機制與 savepoint 隔離

### 效能優化

- 透過平行資料擷取優化儀表板初始載入速度

### 重構

- 使用統一包裝器（`_standardize_response()`）標準化所有 HTTP 端點回應格式
- 所有端點現在都回傳一致的 `{success: bool, data: dict, error: str}` 格式

### 文件

- API 回應格式標準化文件

## [18.0.2.0] - 2025-10-22

### 新增功能

#### WebSocket 整合

- 與 Home Assistant 的 WebSocket 即時連線支援
- 跨進程 WebSocket 請求佇列系統（`ha.ws.request.queue` 模型）
- WebSocket 狀態監控與即時通知
- 可配置的 WebSocket 心跳間隔與設定介面
- 智慧重試機制與重啟冷卻保護
- WebSocket 服務的多資料庫支援
- WebSocket 硬體資訊與控制介面

#### 歷史資料管理

- 歷史資料串流的 WebSocket 訂閱機制
- 完整的歷史資料 API 端點
- 歷史檢視的搜尋 UI 支援，含篩選與分組功能
- 歷史清單檢視中的實體名稱與 entity_id 顯示欄位
- 圖表資料結構強化，加入 entity_name 與 entity_id_string 欄位

#### 即時通知

- 集中式 bus bridge 模式實作（`HaBusBridge`）
- 透過 Odoo bus 的統一即時通知系統
- 即時狀態變更通知，包含新舊狀態追蹤
- 前端的即時 WebSocket 狀態更新

#### 實體管理

- 實體群組標籤系統，支援多對多關係
- 實體群組的顏色欄位支援，含 many2many_tags 小工具
- 自訂實體群組標籤排序的序列欄位
- HA 實體的友善名稱欄位
- 基於區域的儀表板，含 Home Assistant 區域管理

#### 裝置控制

- 統一的 `EntityController` 元件，支援各領域專屬控制
- 裝置控制 API 實作
- Home Assistant 裝置的完整控制流程

#### UI/UX 改進

- 現代化的設定介面，含專屬 WOOW HA 區段
- 儀表板 action 重新命名為 `ha_info_dashboard` 以提升清晰度
- ACE 編輯器顯示的 JSON 轉字串轉換

### 變更

- 將 `state` 欄位重新命名為 `entity_state` 以避免與 Odoo 保留欄位衝突
- WebSocket 請求佇列模型重新命名，加入 `ha` 前綴以保持一致性（`ws.request.queue` → `ha.ws.request.queue`）
- 將 `view_mode` 從 `tree` 更新為 `list` 以符合 Odoo 18 相容性
- 提取 `WebSocketClient` 並統一 API 呼叫邏輯
- 將 WebSocket 心跳間隔改為動態可配置
- 更新選單配置以提升組織架構

### 修復

- 實體示範中無法使用 `ha_data` 服務的錯誤處理
- 資料庫序列化失敗的重試機制
- WebSocket API 呼叫的時區處理
- 容器重啟後保留 HA 設定

### 移除

- 測試程式碼與未使用的感測器模型
- queue_job 依賴項

### 文件

- 歷史端點的完整 WebSocket API 文件
- Bus 機制比較指南（useBus vs bus_service.subscribe）
- Home Assistant 歷史記錄去重策略研究
- 文件結構重組
- WebSocket 訂閱實作文件（v1.2）
- last_changed 與 last_updated 欄位說明

### 基礎設施

- Odoo 的 Nginx 反向代理配置，支援 WebSocket
- 強化卸載 hook，含完整資料清理

## [18.0.1.1] - 前一個版本

初始版本，具備基本的 Home Assistant 整合功能。

### 新增功能

- 從 Home Assistant 同步基本實體
- 實體顯示的儀表板檢視
- 與 Home Assistant 的 REST API 整合
- HA 連線設定的配置管理
