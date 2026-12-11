# CP4 MIN 工程設計與 RTL 補充

- [單週期設計主報告](CP4_REPORT.md)說明歷史 MIN 編碼、資料路徑及控制。[PDF](CP4_REPORT.pdf)
- [五級管線補充](CP4_PIPELINE_SUPPLEMENT.md)說明 forwarding、stall 與 flush 的設計與軟體模型。[PDF](CP4_PIPELINE_SUPPLEMENT.pdf)
- [原公開驗證](verification/README.md)包含單週期行為、管線模型及圖面連線檢查。以 Python 3.11 執行 `python -I -B verification/run_verification.py`。
- [RTL 工程補充](rtl_enhancement/README.md)連到新子系統、雙模擬器驗證、合成實驗、波形及重現指令。歷史 MIN 的 funct3=000 與官方 THRESHOLD 相同，官方 MIN funct3=010 在這項歷史配置下不受支援。

原 32 件設計檔案逐位元組保留。新 RTL 是組合執行子系統，管線驗證仍由既有軟體模型提供。

