import pandas as pd
import time
import datetime
import os
from firebase_utils import get_ref

# CẤU HÌNH
MASTER_FILE = "master_data.csv"
HISTORY_FOLDER = "Firebase_History"
SYNC_INTERVAL = 60    # 60s quét 1 lần
KEEP_RECORDS = 2000   # Giữ 2000 bản ghi mới nhất MỖI KHO trên Firebase

def get_existing_records():
    """
    Đọc file Master để lấy danh sách các bản ghi đã lưu.
    Trả về một tập hợp (set) các tuple: (time_local, node_id)
    Để check trùng cực nhanh.
    """
    if not os.path.exists(MASTER_FILE):
        return set()
    try:
        # Chỉ đọc 2 cột cần thiết
        df = pd.read_csv(MASTER_FILE, usecols=['time_local', 'node_id'])
        
        # Nếu file cũ chưa có cột node_id, coi như tất cả là node_1
        if 'node_id' not in df.columns:
            df['node_id'] = 'node_1'
        
        # Tạo set các cặp
        existing = set(zip(df['time_local'], df['node_id']))
        return existing
    except:
        return set()

def save_to_daily_log(df):
    """Lưu backup dữ liệu chia theo từng ngày vào thư mục History"""
    if not os.path.exists(HISTORY_FOLDER):
        os.makedirs(HISTORY_FOLDER)
        
    df_temp = df.copy()
    # Chuyển cột thời gian sang dạng datetime để tách ngày
    df_temp['dt'] = pd.to_datetime(df_temp['time_local'], errors='coerce')
    
    # Nhóm theo ngày để lưu vào từng file
    for date, group in df_temp.groupby(df_temp['dt'].dt.date):
        file_name = f"{HISTORY_FOLDER}/{date}.csv"
        # Bỏ cột dt phụ trợ trước khi lưu
        data_to_save = group.drop(columns=['dt'])
        
        if os.path.exists(file_name):
            try:
                # Check trùng trong file ngày
                existing = pd.read_csv(file_name)
                if 'node_id' not in existing.columns: existing['node_id'] = 'node_1'                
                existing_keys = set(zip(existing['time_local'], existing['node_id']))
                
                # Lọc bỏ dòng đã tồn tại
                data_to_save = data_to_save[
                    ~data_to_save.set_index(['time_local', 'node_id']).index.isin(existing_keys)
                ]              
                if not data_to_save.empty:
                    data_to_save.to_csv(file_name, mode='a', header=False, index=False)
            except:
                pass # Lỗi file backup thì bỏ qua, không làm dừng hệ thống chính
        else:
            data_to_save.to_csv(file_name, index=False)

def clean_node_data(ref_path, all_keys):
    """Hàm xóa bớt dữ liệu cũ trên Firebase để tiết kiệm dung lượng"""
    if len(all_keys) > KEEP_RECORDS:
        all_keys.sort() # Sắp xếp theo thời gian
        # Lấy các key cũ thừa ra
        keys_to_delete = all_keys[:(len(all_keys) - KEEP_RECORDS)]
        
        print(f"   🗑️  Dọn dẹp {ref_path}: Đang xóa {len(keys_to_delete)} bản ghi cũ...")
        
        # set giá trị thành None là xóa
        node_ref = get_ref(ref_path)
        update_data = {k: None for k in keys_to_delete}
        node_ref.update(update_data)

def sync_and_smart_clean():
    print(f"\n[{datetime.datetime.now().strftime('%H:%M:%S')}] 🔄 Bắt đầu đồng bộ đa kho...")
    
    try:
        #Lấy dữ liệu cũ để so sánh
        existing_records = get_existing_records()
        
        #Lấy toàn bộ dữ liệu từ Firebase
        ref = get_ref("/telemetry")
        all_nodes_data = ref.get()
        
        if not all_nodes_data:
            print("   💤 Firebase chưa có dữ liệu tại /telemetry.")
            return

        new_rows = []
        
        # Duyệt qua từng Kho
        for node_id, records in all_nodes_data.items():
            if not isinstance(records, dict): continue
            node_keys = list(records.keys())           
            # Duyệt qua từng bản ghi dữ liệu
            for key, val in records.items():
                if isinstance(val, dict) and "T" in val and "time_local" in val:                    
                    # Check trùng
                    if (val["time_local"], node_id) in existing_records:
                        continue                    
                    # Chuẩn bị dòng dữ liệu mới
                    row = val.copy()
                    row["node_id"] = node_id                  
                    # Điền số 0 nếu thiếu cột cảnh báo
                    for col in ["basicAlarm", "smartAlarm", "earlyWarning"]:
                        if col not in row: row[col] = 0                   
                    new_rows.append(row)

            # DỌN DẸP FIREBASE
            clean_node_data(f"/telemetry/{node_id}", node_keys)

        # Lưu dữ liệu mới xuống máy
        if new_rows:
            print(f"   📥 TÌM THẤY {len(new_rows)} DÒNG MỚI -> ĐANG LƯU...")           
            df_new = pd.DataFrame(new_rows)            
            # Sắp xếp lại cột
            required_cols = ["time_local", "node_id", "T", "RH", "basicAlarm", "smartAlarm", "earlyWarning"]
            for c in required_cols:
                if c not in df_new.columns: df_new[c] = 0          
            # Chỉ lấy đúng cột cần thiết
            df_new = df_new[required_cols]
            # Lưu Backup theo ngày
            save_to_daily_log(df_new)           
            # Lưu vào Master File
            if os.path.exists(MASTER_FILE):
                df_new.to_csv(MASTER_FILE, mode='a', header=False, index=False)
            else:
                df_new.to_csv(MASTER_FILE, index=False)
                
            print(f"   ✅ Đã cập nhật thành công vào {MASTER_FILE}.")
        else:
            print("   ✅ Dữ liệu trên máy đã mới nhất.")

    except Exception as e:
        print(f"   ❌ LỖI SYNC: {e}")

if __name__ == "__main__":
    print(f"🚀 Service Sync v4 (Multi-Node + Auto Clean) đang chạy...")
    print(f"⏱️ Chu kỳ quét: {SYNC_INTERVAL} giây")
    print(f"💾 Giữ lại trên Cloud: {KEEP_RECORDS} dòng/node")
    print("-------------------------------------------------------")
    
    while True:
        sync_and_smart_clean()
        time.sleep(SYNC_INTERVAL)