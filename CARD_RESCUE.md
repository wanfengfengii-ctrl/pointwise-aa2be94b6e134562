# 来源卡停出与补配

原校样、纸路、收件和领取接口见 README.md。新增请求沿用原 JSON 编号约定。两个新增 POST 成功返回 200。成功号的同参 POST 在重开后仍返回首次办理结果。已办号改参和业务冲突返回 409。未知引用或未知办理号返回 404。

## 裁切员停出

`POST /fixture/retire-card` 接收 `request_id` 和 `action_id`。返回 `retirement_id`（即 `request_id`）、`action_id`、`sheet_id` 和 `job_id`。按 `GET /fixture/retire-card/{request_id}` 可领回同一原执。

停出只用于已切开且卡口尚未实出的原张。卡口先实出时，停出申请返回 409，原实出仍可复领。停出先成时，`GET /cuts/{action_id}` 的 `pieces.card.state` 为 `retired`，`pieces.card.evidence` 为 `null`。按原入口推进此卡返回 409。作品口照常推进。同一切口已有停出原执时，另号申请停出返回 409。

## 柜台登记补配

`POST /card-rescues` 接收 `request_id`、`retirement_id` 和 `donor_receipt_id`。供卡号取自原实收接口。停出原执指向受援原张，受援张须已实收作品。供卡须来自另一原张，已实收且冻结版号相同。两份同文异号的冻结版各自独立。同一卡的不同收件号仍对应同一张实物卡。每张受援原张和每张供卡各只成功登记一次。已随领件签出的卡不可登记。

登记响应给出 `request_id`、`retirement_id`、`donor_receipt_id`、`recipient_sheet_id`、`donor_sheet_id` 和 `policy`。`GET /card-rescues/{request_id}` 还返回 `issued_to`。该字段在卡已随正式领件签出时为领件原张号，其余时候为 `null`。全服务统一采用并展示下列一种口径。

- `registration` 表示登记成功即为受援原张保留这张卡。供卡原张后来齐套也须等待。
- `first_issue` 表示登记后仍保留供卡原张的普通首签资格。普通套或补配套中先签成的一方取得这张卡。

## 领件和收件出处

仍通过 `POST /claims` 按原张领件。因划拨失去用卡资格时返回 200、`state: "waiting"`、`receipt: null` 和说明原因的 `reason`。成功仍返回 `state: "issued"` 和固定首执，沿原领取入口复领。补配首执的 `receipt.package.sheet_id` 指向受援原张，`receipt.package.rescue` 记录 `request_id` 和 `retirement_id`。两联来源仍放在 `receipt.package.pieces.art.source` 与 `receipt.package.pieces.card.source`，各自保留真实原张、作业、切口、实出发生号及首次有效收件号。来自 S2 的卡仍以 S2 核收，补配登记后可用原收件号查到这份实收。其他普通领件及旧首执沿用原格式和办理规则。

## 两张同版纸的办理例子

`card_rescue_sample.py` 在原服务上准备 S1 和 S2。两张用 R1，S1 的 C1 已实出并实收作品，S2 的 C2 已实出并实收来源卡。原服务可检查 S1 待件及错张收件退回。样例中的 `prepare(url)` 可在空服务上单独准备至这一步。

C1 卡口停出后用原执登记补配，再实收 S2 的作品。若先领 S2，`registration` 下 S2 等待且 S1 可签，`first_issue` 下 S2 可签且 S1 等待。在这条序列上若先领 S1，两种口径都允许 S1 签出，卡的来源仍为 S2。若 C1 的卡先实出，停出申请退回，凭该申请号无法办理补配。
