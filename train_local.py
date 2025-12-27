import pandas as pd
import numpy as np
import joblib
import random
import os
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report

MASTER_FILE = "master_data.csv"
MODEL_PATH = "ai_model.pkl"
COLS_PATH = "model_columns.pkl"

# Ngưỡng
TEMP_MAX = 34.5; TEMP_MIN = 18.5
RH_MAX = 59.0; RH_MIN = 31.0

def inject_ramp_anomalies(df, n_sequences=50):
    """Tiêm dữ liệu giả lập TĂNG DẦN (Chỉ chạy trên dữ liệu của 1 node con)"""
    if df.empty or len(df) < 20: return df
    
    df_aug = df.copy()
    # Reset index để truy cập bằng số nguyên
    df_aug = df_aug.reset_index()   
    indices = np.random.choice(df_aug.index[:-10], size=n_sequences, replace=True) 
    for idx in indices:
        if idx + 6 >= len(df_aug): continue        
        start_temp = df_aug.at[idx, 'T']
        for i in range(6):
            new_val = start_temp + (i * 0.8) 
            if new_val > 45: new_val = 45 
            df_aug.at[idx + i, 'T'] = new_val           
    # Trả lại index là timestamp
    return df_aug.set_index('timestamp')

def process_single_node(df_node, node_name):
    print(f"   ⚙️ Đang xử lý dữ liệu cho: {node_name} ({len(df_node)} dòng)...")
    
    # Resample về 1 phút để lấp lỗ trống
    df_node = df_node.set_index('timestamp').sort_index()
    df_node = df_node.resample('1min').mean(numeric_only=True).interpolate()    
    #Tiêm dữ liệu giả lập
    df_node = inject_ramp_anomalies(df_node, n_sequences=int(len(df_node)/10))  
    # Tạo đặc trưng
    windows = [3, 6] 
    for w in windows:
        for col in ['T', 'RH']:
            # Xu hướng trung bình
            df_node[f'{col}_mean_{w}'] = df_node[col].rolling(window=w).mean()
            # Độ biến động
            df_node[f'{col}_std_{w}'] = df_node[col].rolling(window=w).std().fillna(0)
            # Tốc độ thay đổi
            df_node[f'{col}_diff_{w}'] = df_node[col].diff(periods=w).fillna(0)

    df_node['hour'] = df_node.index.hour
    df_node['minute'] = df_node.index.minute
    
    # Gán nhãn Nhìn tương lai 15p của CHÍNH NODE ĐÓ
    indexer = pd.api.indexers.FixedForwardWindowIndexer(window_size=15)
    
    fut_T_max = df_node['T'].rolling(window=indexer).max()
    fut_T_min = df_node['T'].rolling(window=indexer).min()
    fut_RH_max = df_node['RH'].rolling(window=indexer).max()
    fut_RH_min = df_node['RH'].rolling(window=indexer).min()
    
    is_future_bad = (fut_T_max > TEMP_MAX) | (fut_T_min < TEMP_MIN) | \
                    (fut_RH_max > RH_MAX) | (fut_RH_min < RH_MIN)
    
    df_node['label'] = is_future_bad.astype(int)
    
    return df_node.dropna()

def train_ai():
    print("🚀 TRAINING AI (MULT-NODE SUPPORT)")
    
    if not os.path.exists(MASTER_FILE): 
        print("❌ Chưa có file master_data.csv"); return
    
    df = pd.read_csv(MASTER_FILE)
    df['timestamp'] = pd.to_datetime(df['time_local'])

    if 'node_id' not in df.columns:
        df['node_id'] = 'node_1'
        
    all_processed_data = []

    # Tách dữ liệu ra từng cụm để xử lý
    for node_id, node_data in df.groupby('node_id'):
        processed_node = process_single_node(node_data.copy(), node_id)
        all_processed_data.append(processed_node)
        
    if not all_processed_data:
        print("❌ Không đủ dữ liệu hợp lệ."); return

    # Gộp lại thành 1 cục to để huấn luyện
    df_final = pd.concat(all_processed_data)

    # Clean data
    drop_cols = ['label', 'basicAlarm', 'smartAlarm', 'earlyWarning']
    # Lọc lấy các cột feature
    features = [c for c in df_final.columns if c not in drop_cols and c not in ['time_local', 'source_file', 'node_id']]
    
    X = df_final[features]
    y = df_final['label']

    print(f"📊 Tổng dữ liệu huấn luyện: {len(X)} dòng. Số mẫu nguy hiểm: {y.sum()}")

    if len(y.unique()) < 2:
        print("⚠️ Dữ liệu quá an toàn (toàn số 0), AI không học được gì.")
        return

    # Chia tập train/test
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, shuffle=True, random_state=42)
    
    model = GradientBoostingClassifier(n_estimators=100, learning_rate=0.1, max_depth=3, random_state=42)
    model.fit(X_train, y_train)

    print(f"🏆 Độ chính xác trên tập Test: {model.score(X_test, y_test)*100:.2f}%")
    print(classification_report(y_test, model.predict(X_test)))
    
    # Lưu model
    joblib.dump(model, MODEL_PATH)
    joblib.dump(features, COLS_PATH)
    print("💾 Đã lưu model (AI đã học được kinh nghiệm từ CẢ 2 KHO)!")

if __name__ == "__main__":
    train_ai()