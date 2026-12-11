# RTL 工程補充

閱讀 [工程補充 Markdown](CP4_RTL_SUPPLEMENT.md) 或 [PDF](CP4_RTL_SUPPLEMENT.pdf)。[原始碼](rtl/cp4_min_execute.sv)實作歷史 MIN 及 RV32I ADD／SLT。合規差異見補充第 4 節。本配置接受 0x00B5050B 並拒絕官方 MIN 0x00B5250B。

| 項目 | 檔案 |
|---|---|
| 雙模擬器、Python oracle、變異及 SAT | [verification](verification/verify_phase3.py)、[驗證摘要](results/verification_summary.json) |
| 受控合成與 VCD 圖面 | [synthesis](synthesis/analyze_phase4.py)、[資源統計](results/synthesis_comparison.csv)、[波形資料](results/waveform-verified.json) |
| 工程圖 | [RTL 架構](figures/cp4_execution_architecture.svg)、[MIN／ADD／SLT](figures/cp4_waveform_min_alu.svg)、[寫回／PC+4](figures/cp4_waveform_writeback_pc.svg) |

## 重現

需要 Python 3.11、Matplotlib、Pillow、現有 Windows OSS CAD Suite 及可直接執行的 C++20 編譯器。實測 Icarus／vvp 14.0 devel、Verilator 5.053 devel、Yosys 0.69+274、MinGW GCC 14.2.0。從本目錄執行，或從其他目錄使用腳本的完整路徑。將以下引數換成已安裝工具的位置與候選封存之外的輸出目錄。

```text
python -I -B reproduce.py --suite <OSS-CAD-root> --gxx <g++.exe> --out <output-dir>
```

入口先檢查來源清單，用既有 Icarus 編譯 SystemVerilog RTL 與測試台，用既有 Verilator 轉譯並以 C++20 編譯器建置另一個新模擬執行檔。兩套新產生的模擬程式執行同一語料、變異、SAT、六案合成與圖面重現。輸出含逐筆 CSV、原始日誌、分析網表、VCD、重現圖與 release_reproduction.json。意外失敗以非零碼退出。候選隔離副本重播實測約 53 秒，產生約 57.4 MB 證據。建議預留至少 100 MB 以容納暫存檔。實際耗時取決於本機編譯器與磁碟。程式不安裝工具。Verilator C++ runtime 與 MinGW 標頭可能報兩項描述元巨集重定義，詳細限制見補充第 10 節。

[正式包首頁](../README.md)連到原有七套公開驗證。

封存保留一份[標準 VCD](results/wave-a.vcd)，包含全部 11 個案例與 13 條繪圖訊號。[波形核對資料](results/waveform-verified.json)供圖面重現。公開重播仍會以 Icarus 產出並比較兩份新 VCD，雙模擬器差分流程仍各自執行。

