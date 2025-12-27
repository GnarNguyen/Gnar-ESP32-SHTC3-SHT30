import pandas as pd
import glob
import os

# CẤU HÌNH NGƯỠNG
TEMP_MAX = 34.5
TEMP_MIN = 18.5
RH_MAX = 59.0
RH_MIN = 31.0

MASTER_FILE = "master_data.csv"

def process_all_data():
    print("="*50)
    print(f"🚀 BẮT ĐẦU XỬ LÝ DỮ LIỆU (LOGIC MIN-MAX)")
    print("="*50)

    all_files = glob.glob("**/*.csv", recursive=True)
    raw_files = [f for f in all_files if MASTER_FILE not in f and "fixed" not in f and not f.startswith("~$")]

    if not raw_files:
        print("❌ Không tìm thấy file dữ liệu thô (.csv) nào!")
        return

    master_data = []

    for file_path in raw_files:
        print(f"\n➡️ Đang đọc: {file_path}")
        try:
            df = pd.read_csv(file_path, header=None)
            if df.shape[1] < 3: continue

            df = df.iloc[:, :3]
            df.columns = ["raw_time", "T", "RH"]

            df["T"] = pd.to_numeric(df["T"], errors='coerce')
            df["RH"] = pd.to_numeric(df["RH"], errors='coerce')

            df["timestamp"] = pd.to_datetime(df["raw_time"], format="%m/%d/%Y %I:%M:%S %p", errors='coerce')
            if df["timestamp"].isna().any():
                 df.loc[df["timestamp"].isna(), "timestamp"] = pd.to_datetime(df.loc[df["timestamp"].isna(), "raw_time"], errors='coerce')

            df = df.dropna(subset=["timestamp", "T", "RH"])
            if df.empty: continue

            df["time_local"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")
            
            # LOGIC
            is_bad_T = (df["T"] > TEMP_MAX) | (df["T"] < TEMP_MIN)
            is_bad_RH = (df["RH"] > RH_MAX) | (df["RH"] < RH_MIN)
            
            df["basicAlarm"] = (is_bad_T | is_bad_RH).astype(int)           
            df["smartAlarm"] = 0
            df["earlyWarning"] = 0
            
            final_cols = ["time_local", "T", "RH", "basicAlarm", "smartAlarm", "earlyWarning"]
            df_clean = df[final_cols].copy()
            df_clean["source_file"] = os.path.basename(file_path)

            master_data.append(df_clean)
            print(f"   ✅ OK! Lấy được {len(df_clean)} dòng.")

        except Exception as e:
            print(f"   ❌ Lỗi file này: {e}")

    if master_data:
        final_df = pd.concat(master_data).sort_values("time_local")
        final_df.to_csv(MASTER_FILE, index=False)
        print(f"\n🎉 Đã cập nhật Master Data với logic Min-Max (Tổng: {len(final_df)} dòng).")
        print("👉 Hãy chạy lại 'python train_local.py' để AI học logic mới!")
    else:
        print("\n⚠️ Không có dữ liệu.")

if __name__ == "__main__":
    process_all_data()