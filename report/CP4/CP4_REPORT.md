# CP4 — MIN Custom Instruction Datapath Design

**學號 1114405029**

## 1. 指令規格與解碼

`MIN rd, rs1, rs2` 比較兩個 32 位元二補數來源，將有號值較小的原始位元組合寫入 `rd`。兩來源先讀舊值，故 `rd` 可以與任一來源重疊。兩數相等時，本設計選第二來源，寫回共同值。讀取 `x0` 得 0，寫入 `x0` 則丟棄。

| 位元 | [31:25] | [24:20] | [19:15] | [14:12] | [11:7] | [6:0] |
|---|---|---|---|---|---|---|
| R-type 欄位 | funct7 | rs2 | rs1 | funct3 | rd | opcode |
| 本組 MIN | 0000000 | 第二來源索引 | 第一來源索引 | 000 | 目的索引 | 0001011 |

主控以 `(instr & 0xFE00707F) == 0x0000000B` 比對完整編碼，三個索引欄位可各自為 0–31。命中時，主控令 `ALUOp=CUSTOM_MIN`，由 ALU Control 產生 `ALUControl=MIN`。兩者是本設計的符號定義。

### 編碼配置說明

圖及實例採本組 CP3 的歷史編碼。公開表的 MIN 使用 `funct3=010`，公開 THRESHOLD 則與歷史 MIN 的 opcode、funct3、funct7 完全相同。共用解碼器在同一配置下無法區分兩者。以相同的 `rd=x10, rs1=x10, rs2=x11` 欄位為例，本組 MIN 為 `0x00B5050B`，公開 MIN 為 `0x00B5250B`。本設計的功能驗證適用於本組配置，公開編碼合規仍待確認。目前未取得歷史編碼的書面例外核准。 [官方編碼分配表，第 2、7 列](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/before-mid-term/custom0_encoding_plan.csv#L1-L7)

### 設計基底

依 W11 的單週期處理器與控制主題，以及 W12 的 datapath 圖與簡短說明要求，採用提案的 RV32I 教學架構。指令與資料記憶體分離，組合路徑在一個週期內計算，由 PC 和 Register File 在時脈邊緣更新。本模型假設基底 ALU 已能提供 signed SLT 比較條件。

<!-- page -->

## 2. 單週期處理器資料路徑

![圖 1。MIN 單週期資料路徑](figures/MIN_SINGLE_CYCLE_DATAPATH.svg)

圖 1　實線表示 MIN 使用的資料流，紫色點線表示控制，灰色虛線表示未選或未使用的路徑。實心點代表接合，交叉處有間隙表示不相接。Data Memory 仍收到 ALUResult 位址及 RF 的寫入資料線，讀寫使能均為 0。

<!-- page -->

## 3. ALU 內部擴充

![圖 2。ALU 內部 MIN 擴充](figures/MIN_ALU_DETAIL.svg)

圖 2　`ALUB` 是 ALUSrc MUX 後的第二運算元。MIN 中 `ALUSrc=0`，所以 `ALUB=B`。既有 signed SLT 條件 `LT` 驅動新增的 32 位選值 MUX，延伸後的 ALU selector 將 `MinValue` 選為 32 位 `ALUResult`。其餘基底 ALU 運算以方塊示意，完整運算選擇電路與各 RV32I ALU 運算的實作超出本 MIN 擴充圖的範圍。

<!-- page -->

## 4. 執行流程與控制

1. PC 送出指令位址，Instruction Memory 輸出 32 位指令，同時計算 PC+4。主控比對完整 MIN 編碼。
2. `rs1` 與 `rs2` 索引送入 Register File 的讀址埠，`rd` 送寫址埠。ALUSrc 選第二個暫存器值，兩個 32 位元值進入 ALU。
3. 符號不同時，A 為負且 B 為非負才有 `LT=1`。符號相同時，兩數採相同的有號偏移，無號順序也就是有號順序。故 `LT = (A[31] != B[31]) ? A[31] : unsigned(A) < unsigned(B)`，可處理兩端極值。僅取截斷減法的符號會在跨符號溢位時失效。
4. 選值 MUX 以 `LT=1` 選 A，否則選 B。ALU 結果選擇器輸出原始 32 位元 `MinValue`。寫回 MUX 選此值，時脈邊緣寫入非零目的暫存器。PC 同時更新為 PC+4。

| 訊號 | MIN 設定 | 用途 |
|---|---|---|
| RegWrite | 1 | 既有寫回許可 |
| RF_WE | RegWrite AND (rd != 0) | Register File 局部抑制 x0 寫入 |
| ALUSrc | 0 | 選第二個暫存器值，略過立即數 |
| MemRead、MemWrite | 0、0 | 關閉資料記憶體讀寫 |
| ResultSrc | 00 | 選 ALUResult。01 為 MemData，10 為 PC+4，11 保留 |
| Branch、Jump | 0、0 | MIN 不發出分支或跳躍 |
| Taken、PCSrc | Taken 不影響結果、PCSrc=0 | PCSrc = Jump OR (Branch AND Taken)，0 選 PC+4 |
| ALUOp、ALUControl | CUSTOM_MIN、MIN | 既有介面增加符號操作類別 |
| ImmSrc、TargetBase | NONE、PC | NONE 輸出 0，目標位址路徑不被採用 |
| LT | 由 A、B 的有號比較產生 | ALU 內部一位訊號，控制新增 MIN MUX |

### 硬體重用與新增邏輯

沿用 PC、加 4、Next-PC MUX、Instruction Memory、Register File、既有運算元線、ALUSrc MUX 與寫回路徑。若基底能取得正確 signed LT，可重用該條件。新增一個 32 位元 2:1 MUX，擴充主控比對、ALU Control 的操作類別和 ALU 結果選擇。基底若無法提供此條件，才需補有號比較邏輯。新選擇器與扇出可能影響組合延遲，尚未量測實際成本。

<!-- page -->

## 5. 代表執行例、驗證與參考資料

| 情境 | 來源 A、B | LT | 選值 |
|---|---|---|---|
| 同為正數 | 7、4 | 0 | B = 4 |
| 混合符號 | 3、−2 | 0 | B = −2 |
| 減法溢位敏感 | −2147483648、1 | 1 | A = −2147483648 |
| 相等 | −5、−5 | 0 | B = −5 |

以 `min x10,x10,x11`（`0x00B5050B`）及 `PC=0x00000100` 為例。讀址 10 取得 `A=0x00000003`，讀址 11 取得 `B=0xFFFFFFFE`。A 非負、B 為負，因此 `LT=0`，選出 B。ALUResult 與寫回值都是 `0xFFFFFFFE`，寫入 x10 時使用的是本週期先讀出的舊 x10。下一 PC 為 `0x00000104`。極值例若只看 `0x80000000−1` 的低 32 位符號，會得到正的 `0x7FFFFFFF` 並選錯，圖 2 的有號比較避免這種錯誤。

### 驗證與界線

以獨立有號整數參考計算、解碼驗證與架構狀態模型檢查本設計。重現的檢查共 224,714 項，零失敗，涵蓋解碼條件、暫存器索引、隨機與邊界比較、x0、重疊及 PC+4。另核對正式圖的 55 條連線、5 組選擇器與 7 項執行例數值，並檢視實際圖面。這些結果屬設計級驗證。完整 RTL、實體處理器、全 RV32I 回歸、完整非法指令陷阱、閘級時序、面積及功耗均未驗證。

### 技術來源與 AI 使用

- 課程平台 W11（2026-11-17）與 W12（2026-11-24）課程說明，以及本組 CP1–CP3 的 MIN 語意與歷史 R-type 編碼。
- 官方課程倉庫，main commit `46c099c29b5bc51fe7b33edc4db2b33c392ac9b1`。 [課程行事曆與編碼表](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/README.md#L68-L132) · [MIN 規格](https://github.com/DevSecOpsLab-CSIE-NPU/2026-Computer-Architecture/blob/46c099c29b5bc51fe7b33edc4db2b33c392ac9b1/HOMEWORK.md#L226-L230)
- [RISC-V RV32I Base Integer Instruction Set](https://docs.riscv.org/reference/isa/unpriv/rv32.html)。
- OpenAI Codex 協助技術資料查核、架構設計、製圖、撰寫及驗證。ChatGPT 協助審查架構、控制訊號、圖文與驗證方法。另以獨立 Codex 工作階段進行技術驗收。核對依據包括課程與前置規格、獨立有號參考模型、解碼與架構測試、SVG 連線及渲染圖面。
