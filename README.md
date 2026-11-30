# 社区版画节双联制作台

作者提交作品与来源卡。校样员核对双联布局并定版，装印员给每张实物登记原张号，裁切员装夹并分别推进两口，收件员核收实际交出的一联，发放员领取该原张的成套作品。换班时可以按原号查询并续办。

## 启动与验证

需要 Python 3.11 标准库。所有路径相对于项目根目录。

```sh
python3 -B -m fulfilment.service --state ./desk-state --port 8765
python3 -B demo.py
python3 -B check_project.py
```

服务监听 `127.0.0.1`。运行台在提供 `check_project.py` 后可使用最后一条命令运行完整回归。演示和测试自行使用独立临时目录，运行台的业务目录由 `--state` 指定。目录内 `production.sqlite3` 保存校样定版、装印和纸路事实，`counter.sqlite3` 保存实收、拒收、领取申请和首执。重开时复用目录。初始化不植入样例，也不覆盖已保存的记录。

## 接口与工作顺序

POST 使用 `Content-Type: application/json` 和 JSON 对象。业务编号使用最多 64 个字母、数字、点、短横线或下划线，首字符须为字母或数字。`art` 代表作品联，`card` 代表来源联。

1. 作者交稿后由校样员向 `POST /releases` 提交 `release_id`、`paper`、`cut` 和 `pieces`。`paper` 含 `width`、`height`。`cut` 含 `axis` 和 `position`。`pieces` 以 `art`、`card` 为键，每联给出 `text` 和 `[left, top, right, bottom]` 格式的 `rect`。
2. 坐标从纸面左上角起算，单位为整数毫米。`axis: "x"` 表示竖裁线，`axis: "y"` 表示横裁线。作品位于低坐标侧，来源卡位于高坐标侧。以纸宽 200、高 100 和 `x=100` 为例，两联分别占 `[0,0,100,100]` 与 `[100,0,200,100]`，面积各为 10000 平方毫米。把卡左界移到 99 会因跨线被退回。通过时返回 201 和含原坐标及面积的冻结版。`GET /releases/{release_id}` 读取原版。
3. `POST /jobs` 接收 `job_id`、`release_id`、按送裁顺序排列的 `sheets` 原张号列表，返回 201、冻结裁线、顺序和初始进度。两张同版纸仍使用两个原张号。进度可由 `GET /jobs/{job_id}` 查阅。
4. 裁切员用 `POST /fixture/clamps` 提交 `job_id`、`sheet_id`、`slot` 和实际设置的 `cut`。向 `POST /cuts` 提交 `action_id`、`job_id` 和 `sheet_id`，裁切时核对装夹和冻结裁线。切口完成后装夹槽可供下一张使用，前一张仍可独立推进双口。
5. 纸路适配器用 `POST /fixture/advance` 提交 `action_id` 和 `kind`，获得一次实际实出的 `occurrence_id`、原张、作业、联别、位置和口内序号。重复推进已经实出的口返回该次原事实。`GET /cuts/{action_id}` 按两口返回 `pending` 或 `ejected`，查询不会推动纸路。测试的提交前中断和提交后扣留答复通过进程内夹具设置。
6. 实际收件后，向 `POST /receipts` 提交 `receipt_id`、`occurrence_id`、`sheet_id` 和 `kind`。成功响应中的 `receipt` 是首次有效实收，`state` 是当前齐套状态。`GET /receipts/{receipt_id}` 读回有效实收及当前状态。`GET /sheets/{sheet_id}/pending` 可区分 `awaiting_output` 和 `awaiting_intake`。`GET /rejections` 按记录顺序查阅拒收。
7. `POST /claims` 接收 `claim_id` 和 `sheet_id`。缺联时返回 `waiting` 和 `receipt: null`。齐套时返回 `issued` 和固定首执，内含签发时刻、首次领取号、两联正文和实际出处。同张再次申请可以用新号引用首执。
8. 换班后，`GET /claims/{claim_id}` 读取该号已提交的待件或签发结果。待件号要通过同参 POST 重新裁定。已有首执时可按原号 POST 或 GET 复领，时刻和内容均保持原样。
9. 裁切员对已切开且卡口尚未实出的原张，向 `POST /fixture/retire-card` 提交 `request_id` 和 `action_id` 办理永久停出，返回 `retirement_id`（即 `request_id`）、`action_id`、`sheet_id`、`job_id`。`GET /fixture/retire-card/{request_id}` 复领同一原执。停出与首出互斥：卡口先实出时停出返回 409；停出先成后，`GET /cuts/{action_id}` 的卡口 `state` 为 `retired`、`evidence` 为 `null`，再推进卡口返回 409，作品口照常。同切口已有停出原执时另号申请返回 409。
10. 柜台向 `POST /card-rescues` 提交 `request_id`、`retirement_id` 和 `donor_receipt_id` 登记补配。受援原张由停出原执确定且须已实收作品；供卡取自另一原张已实收的来源卡，冻结版号必须相同。每张受援原张和每张供卡各只成功登记一次，已随正式领件签出的卡不可登记。响应含 `request_id`、`retirement_id`、`donor_receipt_id`、`recipient_sheet_id`、`donor_sheet_id`、`policy`；`GET /card-rescues/{request_id}` 另返回 `issued_to`（卡随正式领件签出时为领件原张号，否则为 `null`）。口径由服务统一配置：`registration` 表示登记即保留给受援原张，供卡原张齐套也须等待；`first_issue` 表示普通套与补配套先签者得卡。
11. 补配套仍走 `POST /claims`。因划拨失去用卡资格时返回 200、`state: "waiting"`、`receipt: null` 与说明 `reason`；成功签发的补配首执中 `receipt.package.sheet_id` 指向受援原张，`receipt.package.rescue` 记录 `request_id` 与 `retirement_id`，两联 `source` 各自保留真实原张、作业、切口、实出发生号及首次有效收件号（供卡仍以供卡原张核收，原收件号可继续查得实收）。

划拨口径默认 `registration`，可用启动参数 `--rescue-policy {registration,first_issue}` 或环境变量 `CARD_RESCUE_POLICY` 选定，重开同一状态目录时沿用启动方指定的口径。字段细节见 CARD_RESCUE.md。

输入结构错误返回 400，未知编号返回 404，作业和实体归属冲突、装夹设置冲突、已占用号异参返回 409。不可定版的校样及针对伪件、错张、错联的核收返回 422。校样错误附联别，核收拒绝保留交班记录。拒收不占用有效收件号。正常操作及可续办的待件状态返回 200，定版和装印登记返回 201。

`sample.json` 提供两份固定双联稿和原张登记。演示经本机 HTTP 运行同图、异卡的两张纸，先取得 S1 的作品与 S2 的卡，让已经齐套的 S2 先领，然后重开并补收 S1。普通回归还核对贴线、拒收、原动作查询、同作业两张、提交前后失答、重投和原首执复领。
