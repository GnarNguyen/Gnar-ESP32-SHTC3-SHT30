import pandas as pd
import numpy as np

def resample_5min(df):
    """Gộp dữ liệu lại theo từng 5 phút để lấp lỗ trống và giảm nhiễu"""
    out = []
    # Đảm bảo cột timestamp là datetime
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    # Groupby node_id
    if "node_id" not in df.columns:
        df["node_id"] = "node_1"

    for nid, g in df.groupby("node_id"):
        g = g.set_index("timestamp").sort_index()
        g = g.resample("5T").mean().interpolate(limit=2)
        g["node_id"] = nid
        out.append(g.reset_index())
    
    if not out:
        return pd.DataFrame()
    return pd.concat(out, ignore_index=True)

def add_features(df):
    """Tạo thêm các thông tin cho AI học (xu hướng, dao động)"""
    if df.empty: return df
    
    # Đặc trưng thời gian
    df["minute_of_day"] = df["timestamp"].dt.hour * 60 + df["timestamp"].dt.minute
    df["sin_time"] = np.sin(2 * np.pi * df["minute_of_day"] / 1440)
    df["cos_time"] = np.cos(2 * np.pi * df["minute_of_day"] / 1440)
    
    # Đặc trưng xu hướng: Trung bình/Min/Max 3 phiên gần nhất (15p) và 6 phiên (30p)
    windows = [3, 6] 
    for w in windows:
        for col in ["T", "RH"]:
            # Rolling mean: Nhiệt độ trung bình
            df[f"{col}_mean_{w}"] = df[col].rolling(w, min_periods=1).mean()
            # Rolling std: Độ biến động 
            df[f"{col}_std_{w}"] = df[col].rolling(w, min_periods=1).std().fillna(0)
            # Rolling diff: Tốc độ tăng/giảm nhiệt
            df[f"{col}_diff_{w}"] = df[col].diff(w).fillna(0)
            
    return df.dropna()