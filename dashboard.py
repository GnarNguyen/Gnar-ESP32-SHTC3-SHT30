import streamlit as st
import pandas as pd
import plotly.express as px
import time
import datetime
import joblib
import warnings
import os
import json
from firebase_utils import get_ref

# ====== CẤU HÌNH ======
MASTER_FILE = "master_data.csv"
SETTINGS_FILE = "settings.json"

warnings.filterwarnings("ignore")
st.set_page_config(page_title="Hệ Thống Giám Sát Kho", page_icon="❄️", layout="wide", initial_sidebar_state="expanded")

# ====== CSS GIAO DIỆN ======
st.markdown("""
<style>
    .css-1d391kg {padding-top:1rem;} 
    footer {visibility:hidden;}
    .kpi-card {background: white; border-radius: 12px; padding: 15px; box-shadow: 0 4px 6px rgba(0,0,0,0.05); text-align: center; border: 1px solid #eee;}
    .kpi-val { font-size: 2.2rem; font-weight: 800; color: #333; }
    .kpi-lbl { font-size: 0.9rem; color: #666; text-transform: uppercase; font-weight: 600; margin-bottom: 5px;}
    .status-box {border-radius: 8px; padding: 10px; text-align: center; color: white; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.1); height: 100%; display: flex; flex-direction: column; justify-content: center;}
</style>
""", unsafe_allow_html=True)

# ====== HÀM HỖ TRỢ ======
def safe_float(value, default=0.0):
    """Ép kiểu số an toàn"""
    try: return float(value)
    except: return float(default)

def render_kpi(label, value, unit, color):
    st.markdown(f"""<div class="kpi-card" style="border-top: 4px solid {color}"><div class="kpi-lbl">{label}</div><div class="kpi-val" style="color: {color}">{value}<span style="font-size:1rem; color:#999">{unit}</span></div></div>""", unsafe_allow_html=True)

def render_status_box(label, content, bg_color):
    st.markdown(f"""<div class="status-box" style="background-color: {bg_color};"><div class="status-label">{label}</div><div class="status-content">{content}</div></div>""", unsafe_allow_html=True)

def load_settings():
    if not os.path.exists(SETTINGS_FILE): return {}
    try:
        with open(SETTINGS_FILE, "r") as f: return json.load(f)
    except: return {} 

def save_settings(new_settings):
    with open(SETTINGS_FILE, "w") as f: json.dump(new_settings, f, indent=4)

def send_remote_command(command):
    try:
        get_ref("/commands/manual_control").set(command)
        if command == "UNMUTE": get_ref("/commands/alarm_type").set("CLEAR_ALARM")
        st.toast(f"Đã gửi lệnh: {command}")
    except: pass

@st.cache_resource
def load_ai():
    try: return joblib.load("ai_model.pkl"), joblib.load("model_columns.pkl")
    except: return None, None

def get_hybrid_data(time_range):
    try:
        # Đọc ở /state trước
        current = get_ref("/state").get()
        
        # Nếu /state rỗng, thử đọc ở Root (/) xem có node_1, node_2 không
        if not current:
            root_data = get_ref("/").get()
            if root_data and ('node_1' in root_data or 'Kho1' in root_data):
                current = root_data
                           
            # Mapping lại nếu tên key khác nhau
            if current and 'Kho1' in current and 'node_1' not in current:
                current['node_1'] = current['Kho1']
            if current and 'Kho2' in current and 'node_2' not in current:
                current['node_2'] = current['Kho2']

        # Đọc AI
        ai = get_ref("/ai").get()
        if not ai: ai = {}

        # Xử lý file CSV
        df = pd.DataFrame()
        if os.path.exists(MASTER_FILE):
            try:
                df = pd.read_csv(MASTER_FILE)
                # Đảm bảo có cột node_id
                if 'node_id' not in df.columns:
                    df['node_id'] = 'node_1'
                
                df["time_local"] = pd.to_datetime(df["time_local"], errors='coerce')
                df["T"] = pd.to_numeric(df["T"], errors='coerce')
                df["RH"] = pd.to_numeric(df["RH"], errors='coerce')
                df = df.dropna(subset=["time_local", "T", "RH"])
                if not df.empty: 
                    df = df.sort_values("time_local")
            except Exception as e:
                print(f"Lỗi đọc CSV: {e}")
        
        # Nếu không có CSV, tạo dataframe tạm từ dữ liệu hiện tại để ko lỗi biểu đồ
        if df.empty and current:
            temp_data = []
            for nid, val in current.items():
                if isinstance(val, dict) and 'T' in val:
                    temp_data.append({
                        "time_local": datetime.datetime.now(),
                        "node_id": nid,
                        "T": safe_float(val.get('T')),
                        "RH": safe_float(val.get('RH'))
                    })
            if temp_data:
                df = pd.DataFrame(temp_data)

        return current, ai, df
    except Exception as e:
        st.error(f"Lỗi đọc dữ liệu: {e}") 
        return {}, {}, pd.DataFrame()

# Hàm gửi lệnh điều khiển Node
def send_node_command(node_id, command_str):
    try:
        # 1. Định nghĩa đường dẫn
        path_cmd = f"/{node_id}/control/command"
        path_time = f"/{node_id}/control/timestamp"

        # 2. Gửi lệnh (MUTE hoặc UNMUTE)
        get_ref(path_cmd).set(command_str)
        
        # 3. Ghi lại giờ để log
        get_ref(path_time).set(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        
        # In ra terminal để kiểm tra xem lệnh đã đi chưa
        print(f"🚀 [API] Đã gửi lệnh: {command_str} tới {path_cmd}")
        
        return True
    except Exception as e:
        st.error(f"Lỗi gửi lệnh Firebase: {str(e)}")
        return False
# ==================================================
# HÀM VẼ BIỂU ĐỒ 
# ==================================================
def render_chart(df_node, node_name, col_y, v_min, v_max, unit, color_line):
    if df_node.empty:
        st.info(f"Chưa có dữ liệu cho {node_name}")
        return

    # Ép kiểu số an toàn cho cột dữ liệu
    df_node[col_y] = pd.to_numeric(df_node[col_y], errors='coerce')
    
    # Ép kiểu số an toàn cho ngưỡng
    v_max = safe_float(v_max, 100.0)
    v_min = safe_float(v_min, 0.0)

    # vạch ngưỡng
    data_max = df_node[col_y].max()
    data_min = df_node[col_y].min()
    
    if pd.isna(data_max): data_max = v_max
    if pd.isna(data_min): data_min = v_min

    y_upper = max(data_max, v_max) + 2
    y_lower = min(data_min, v_min) - 2

    # Vẽ biểu đồ
    fig = px.line(df_node, x="time_local", y=col_y, title=f"Biểu đồ {node_name}")
    fig.update_traces(line_color=color_line, line_width=2.5)
    
    # VẼ VẠCH NGƯỠNG
    fig.add_hline(y=v_max, line_dash="dash", line_color="red", 
                  annotation_text=f"MAX: {v_max}{unit}", annotation_position="top right")
    
    fig.add_hline(y=v_min, line_dash="dash", line_color="blue", 
                  annotation_text=f"MIN: {v_min}{unit}", annotation_position="bottom right")

    # Cấu hình giao diện
    fig.update_layout(
        yaxis_range=[y_lower, y_upper], 
        xaxis_title="",
        yaxis_title=f"Giá trị ({unit})",
        hovermode="x unified",
        height=320,
        margin=dict(l=10, r=10, t=30, b=10),
        showlegend=False,
        plot_bgcolor="white"
    )
    fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor='#f0f0f0', showline=True, linewidth=1, linecolor='black')
    fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor='#f0f0f0', showline=True, linewidth=1, linecolor='black')

    st.plotly_chart(fig, use_container_width=True)

# ==================================================
# HÀM UI CHO 1 KHO
# ==================================================
def render_node_ui(node_id, display_name, curr_data, ai_data, t_max, t_min, rh_max, rh_min):
    if not isinstance(curr_data, dict): curr_data = {}
    if not isinstance(ai_data, dict): ai_data = {}

    st.markdown(f"#### 📍 {display_name}")

    t = safe_float(curr_data.get('T', 0))
    rh = safe_float(curr_data.get('RH', 0))
    ai_prob = safe_float(ai_data.get('risk_prob', 0))
    
    # OFFLINE DỰA VÀO THỜI GIAN
    last_update_str = curr_data.get('updated_at', '')
    is_offline = True

    if last_update_str:
        try:
            # Chuyển đổi chuỗi thời gian từ Firebase thành đối tượng thời gian
            last_update = pd.to_datetime(last_update_str)
            # Lấy thời gian hiện tại
            now = datetime.datetime.now()
            # Tính khoảng cách
            diff_seconds = (now - last_update).total_seconds()
            
            # Nếu dữ liệu mới hơn 120 giây -> Coi là ONLINE
            if diff_seconds < 120:
                is_offline = False
        except Exception as e:
            # Nếu lỗi format ngày tháng thì vẫn để offline
            pass

    # Màu sắc KPI
    c_t = "#6c757d" if is_offline else ("#ff4d4f" if t > t_max else "#007bff" if t < t_min else "#28a745")
    c_rh = "#6c757d" if is_offline else ("#13c2c2" if rh > rh_max else "#fa8c16" if rh < rh_min else "#28a745")
    c_ai = "#6c757d" if is_offline else ("#ff4d4f" if ai_prob >= 0.7 else "#faad14" if ai_prob >= 0.4 else "#28a745")

    c1, c2, c3 = st.columns(3)
    with c1: render_kpi("NHIỆT ĐỘ", t, "°C", c_t)
    with c2: render_kpi("ĐỘ ẨM", rh, "%", c_rh)
    with c3: render_kpi("RỦI RO AI", int(ai_prob*100) if not is_offline else 0, "%", c_ai)
    
    st.write("")
    
    # TRẠNG THÁI LOA
    muted_real = curr_data.get('alarmMuted', False)
    cmd_key = f"cmd_pending_{node_id}"
    if cmd_key not in st.session_state:
        st.session_state[cmd_key] = {"action": None, "time": 0}
        
    last_action = st.session_state[cmd_key]
    current_time = time.time()
    is_muted_display = muted_real 
    
    # Ưu tiên hiển thị theo lệnh vừa bấm trên Web trong 3s
    if current_time - last_action["time"] < 3.0:
        if last_action["action"] == "MUTE": is_muted_display = True
        elif last_action["action"] == "UNMUTE": is_muted_display = False

    # Lấy trạng thái báo động
    basic = curr_data.get('basicAlarm', False)
    smart = curr_data.get('smartAlarm', False)
    early = curr_data.get('earlyWarning', False)

    # Box Trạng thái
    if is_offline: b1t, b1c = "MẤT KẾT NỐI", "#677683"
    elif basic: b1t, b1c = "VƯỢT NGƯỠNG", "#dc3545"
    elif smart: b1t, b1c = "AI: NGUY HIỂM", "#a52532"
    elif early: b1t, b1c = "AI: CẢNH BÁO", "#ffc107"
    else: b1t, b1c = "BÌNH THƯỜNG", "#28a745"

    # Box LOA
    if is_muted_display:
        b2t, b2c = "ĐÃ TẮT LOA", "#6c757d" 
    elif (basic or smart) and not is_offline: # Chỉ báo loa kêu khi Online
        b2t, b2c = "LOA ĐANG KÊU!", "#ff4d4f" 
    else:
        b2t, b2c = "LOA ĐANG BẬT", "#28a745"
        
    conn_txt, conn_col = ("OFFLINE", "#dc3545") if is_offline else ("ONLINE", "#28a745")

    b1, b2, b3, b4 = st.columns(4)
    with b1: render_status_box("TRẠNG THÁI", b1t, b1c)
    with b2: render_status_box("LOA", b2t, b2c)
    with b3: render_status_box("KẾT NỐI", conn_txt, conn_col)  
    with b4:
        if not is_offline:
            def handle_click(nid, action):
                send_node_command(nid, action)
                st.session_state[f"cmd_pending_{nid}"] = {"action": action, "time": time.time()}
            if is_muted_display: 
                st.button("🔊 BẬT LOA", key=f"btn_u_{node_id}", on_click=handle_click, args=(node_id, "UNMUTE"), use_container_width=True)
            else: 
                st.button("🔇 TẮT LOA", key=f"btn_m_{node_id}", on_click=handle_click, args=(node_id, "MUTE"), type="primary", use_container_width=True)
# ==================================================
# MODE 1:REALTIME
# ==================================================
@st.fragment(run_every=2)
def render_realtime_mode(time_range_option, selected_node, t_min, t_max, rh_min, rh_max):
    sets = load_settings()
    # Lấy ngưỡng mặc định
    t_max = safe_float(sets.get("t_max", t_max), 34.5)
    t_min = safe_float(sets.get("t_min", t_min), 18.5)
    rh_max = safe_float(sets.get("rh_max", rh_max), 59.0)
    rh_min = safe_float(sets.get("rh_min", rh_min), 31.0)

    # Lấy dữ liệu
    curr_all, ai_all, df = get_hybrid_data(time_range_option)
    
    node_map = {"Kho 1": "node_1", "Kho 2": "node_2"}
    if not curr_all: 
        st.warning(" Đang kết nối Firebase...")
        return

# KPI CARDS 
    st.subheader("TRẠNG THÁI HIỆN TẠI")
    
    # Th 1: XEM TẤT CẢ 
    if selected_node == "Tất cả":
        all_ids = sorted(curr_all.keys()) if curr_all else []
        if not all_ids:
            st.info("Chưa có dữ liệu Realtime.")
        else:
            cols = st.columns(len(all_ids))
            for idx, node_id in enumerate(all_ids):
                d_name = next((k for k, v in node_map.items() if v == node_id), node_id)
                
                n_t_max = safe_float(sets.get(f"{node_id}_t_max", t_max))
                n_t_min = safe_float(sets.get(f"{node_id}_t_min", t_min))
                n_rh_max = safe_float(sets.get(f"{node_id}_rh_max", rh_max))
                n_rh_min = safe_float(sets.get(f"{node_id}_rh_min", rh_min))
                
                with cols[idx]:
                    with st.container(border=True):
                        if ai_all is None:
                            ai_all = {}
                        render_node_ui(node_id, d_name, curr_all.get(node_id), ai_all.get(node_id), 
                                     n_t_max, n_t_min, n_rh_max, n_rh_min)

    # Th 2: XEM CHI TIẾT 1 KHO
    else:
        target_id = node_map.get(selected_node, "node_1")
        n_t_max = safe_float(sets.get(f"{target_id}_t_max", t_max))
        n_t_min = safe_float(sets.get(f"{target_id}_t_min", t_min))
        n_rh_max = safe_float(sets.get(f"{target_id}_rh_max", rh_max))
        n_rh_min = safe_float(sets.get(f"{target_id}_rh_min", rh_min))
        
        render_node_ui(target_id, selected_node, curr_all.get(target_id), ai_all.get(target_id), 
                     n_t_max, n_t_min, n_rh_max, n_rh_min)

    st.divider()
    # XỬ LÝ DỮ LIỆU 
    df_filtered = pd.DataFrame()
    if not df.empty:
        now = df['time_local'].max()
        delta_map = {"30 Phút": 30, "1 Giờ": 60, "6 Giờ": 360, "24 Giờ": 1440, "1 Tuần": 10080, "1 Tháng": 43200}
        minutes = delta_map.get(time_range_option, 60)
        start = now - datetime.timedelta(minutes=minutes)
        df_filtered = df[df['time_local'] >= start]

    # TABS BIỂU ĐỒ 
    t1, t2, t3, t4 = st.tabs(["📈 Diễn biến ", "🎯 Vùng An Toàn", "🧠 Phân tích AI", "📋 Nhật ký sự cố"])
    
    with t1:
        if df_filtered.empty:
            st.info("Chưa có dữ liệu trong khoảng thời gian này.")
        else:
            if selected_node == "Tất cả":
                st.markdown("### 📊 So sánh toàn hệ thống")
                
                # BIỂU ĐỒ NHIỆT ĐỘ
                fig_t = px.line(df_filtered, x="time_local", y="T", color="node_id",
                                title="Diễn biến nhiệt độ ",
                                labels={"T": "Nhiệt độ (°C)", "time_local": "Thời gian", "node_id": "Vị trí"},
                                template="plotly_white")
                
                # Vạch ngưỡng
                fig_t.add_hline(y=t_max, line_dash="dash", line_color="red", annotation_text=f"MAX Chung: {t_max}")
                fig_t.add_hline(y=t_min, line_dash="dash", line_color="blue", annotation_text=f"MIN Chung: {t_min}")
                
                fig_t.update_layout(hovermode="x unified", height=380, legend=dict(orientation="h", y=1.1))
                st.plotly_chart(fig_t, use_container_width=True)

                # BIỂU ĐỒ ĐỘ ẨM
                fig_rh = px.line(df_filtered, x="time_local", y="RH", color="node_id",
                                 title="Diễn biến độ ẩm ",
                                 labels={"RH": "Độ ẩm (%)", "time_local": "Thời gian", "node_id": "Vị trí"},
                                 template="plotly_white")
                
                fig_rh.add_hline(y=rh_max, line_dash="dash", line_color="red", annotation_text=f"MAX Chung: {rh_max}")
                fig_rh.add_hline(y=rh_min, line_dash="dash", line_color="blue", annotation_text=f"MIN Chung: {rh_min}")
                
                fig_rh.update_layout(hovermode="x unified", height=380, legend=dict(orientation="h", y=1.1))
                st.plotly_chart(fig_rh, use_container_width=True)
                
            else:
                # BIỂU ĐỒ CHI TIẾT 1 KHO 
                nid = node_map.get(selected_node)
                df_node = df_filtered[df_filtered['node_id'] == nid] if 'node_id' in df_filtered.columns else df_filtered
                
                if not df_node.empty:
                    # Lấy ngưỡng riêng
                    local_t_max = safe_float(sets.get(f"{nid}_t_max", t_max))
                    local_t_min = safe_float(sets.get(f"{nid}_t_min", t_min))
                    local_rh_max = safe_float(sets.get(f"{nid}_rh_max", rh_max))
                    local_rh_min = safe_float(sets.get(f"{nid}_rh_min", rh_min))

                    st.markdown(f"### 📊 Chi tiết: {selected_node}")
                    
                    # BIỂU ĐỒ NHIỆT ĐỘ
                    fig_t = px.line(df_node, x="time_local", y="T",
                                    title=f"Nhiệt độ {selected_node}",
                                    labels={"T": "Nhiệt độ (°C)", "time_local": "Thời gian"},
                                    template="plotly_white")
                    fig_t.update_traces(line_color="#dc3545", line_width=2)
                    # Vạch ngưỡng RIÊNG
                    fig_t.add_hline(y=local_t_max, line_dash="dash", line_color="red", annotation_text=f"MAX: {local_t_max}")
                    fig_t.add_hline(y=local_t_min, line_dash="dash", line_color="blue", annotation_text=f"MIN: {local_t_min}")
                    fig_t.update_layout(hovermode="x unified", height=350)
                    st.plotly_chart(fig_t, use_container_width=True)

                    # BIỂU ĐỒ ĐỘ ẨM
                    fig_rh = px.line(df_node, x="time_local", y="RH",
                                     title=f"Độ ẩm {selected_node}",
                                     labels={"RH": "Độ ẩm (%)", "time_local": "Thời gian"},
                                     template="plotly_white")
                    fig_rh.update_traces(line_color="#17a2b8", line_width=2)
                    # Vạch ngưỡng RIÊNG
                    fig_rh.add_hline(y=local_rh_max, line_dash="dash", line_color="red", annotation_text=f"MAX: {local_rh_max}")
                    fig_rh.add_hline(y=local_rh_min, line_dash="dash", line_color="blue", annotation_text=f"MIN: {local_rh_min}")
                    fig_rh.update_layout(hovermode="x unified", height=350)
                    st.plotly_chart(fig_rh, use_container_width=True)

                else:
                    st.warning(f"Không có dữ liệu cho {selected_node}")

    # TAB 2: SCATTER PLOT
    with t2:
        if not df_filtered.empty:
            color_col = 'node_id' if 'node_id' in df_filtered.columns else 'T'
            fig = px.scatter(df_filtered, x="T", y="RH", color=color_col, title="Phân bố Nhiệt - Ẩm")
            fig.add_shape(type="rect", x0=t_min, y0=rh_min, x1=t_max, y1=rh_max, line=dict(color="Green", dash="dot"))
            st.plotly_chart(fig, use_container_width=True)

    # TAB 3: AI ANALYSIS
    with t3:
        model, cols_ai = load_ai()
        if model:
            c1, c2 = st.columns(2)
            with c1:
                imp = pd.DataFrame({'F':cols_ai, 'S':model.feature_importances_}).sort_values('S', ascending=False).head(5)
                st.plotly_chart(px.bar(imp, x='S', y='F', orientation='h', title="Yếu tố ảnh hưởng", color='S'), use_container_width=True)
            with c2:
                if not df_filtered.empty:
                    st.plotly_chart(px.density_heatmap(df_filtered, x='time_local', y='T', nbinsx=20, title="Heatmap Nhiệt độ", color_continuous_scale="RdBu_r"), use_container_width=True)

    # TAB 4: NHẬT KÝ SỰ CỐ
    with t4:
        if not df_filtered.empty and 'basicAlarm' in df_filtered.columns:
            alerts = df_filtered[(df_filtered['basicAlarm']==1)|(df_filtered['smartAlarm']==1)|(df_filtered['earlyWarning']==1)]
            if not alerts.empty: 
                cols_to_show = ['time_local', 'node_id', 'T', 'RH', 'basicAlarm', 'smartAlarm']
                valid_cols = [c for c in cols_to_show if c in alerts.columns]
                st.markdown("### ⚠️ Các bản ghi bất thường:")
                st.dataframe(alerts[valid_cols].sort_values("time_local", ascending=False).style.map(lambda x: 'color:red;font-weight:bold' if x==1 else '', subset=['basicAlarm','smartAlarm']), use_container_width=True)
            else: 
                st.success("✅ Hệ thống ổn định.")
# ==================================================
# MODE 2: TRA CỨU
# ==================================================
def render_history_mode(selected_node, t_min, t_max):
    st.markdown("### 🗓️ TRA CỨU LỊCH SỬ")
    if not os.path.exists(MASTER_FILE): st.error("Chưa có file dữ liệu."); return
    
    c1, c2 = st.columns(2)
    with c1: d1 = st.date_input("Ngày BĐ", datetime.date.today()); t1 = st.time_input("Giờ BĐ", datetime.time(8,0))
    with c2: d2 = st.date_input("Ngày KT", datetime.date.today()); t2 = st.time_input("Giờ KT", datetime.datetime.now().time())

    if st.button("🔍 TÌM KIẾM", use_container_width=True):
        try:
            df = pd.read_csv(MASTER_FILE); df['dt'] = pd.to_datetime(df['time_local'])
            start, end = datetime.datetime.combine(d1, t1), datetime.datetime.combine(d2, t2)
            df_view = df[(df['dt'] >= start) & (df['dt'] <= end)].sort_values('dt')
            
            node_map = {"Kho 1": "node_1", "Kho 2": "node_2"}
            if selected_node != "Tất cả":
                tid = node_map.get(selected_node)
                if 'node_id' in df_view.columns: df_view = df_view[df_view['node_id'] == tid]

            if df_view.empty: st.warning("Không có dữ liệu.")
            else:
                st.success(f"Tìm thấy {len(df_view)} dòng.")
                st.download_button("💾 TẢI CSV", df_view.drop(columns=['dt']).to_csv(index=False).encode('utf-8'), "Baocao.csv", "text/csv")

                t_max = safe_float(t_max, 34.5)
                t_min = safe_float(t_min, 18.5)
                df_view['T'] = pd.to_numeric(df_view['T'], errors='coerce')
                df_view['RH'] = pd.to_numeric(df_view['RH'], errors='coerce')

                # Vẽ 2 biểu đồ song song
                c1, c2 = st.columns(2)
                with c1:
                    fig_t = px.line(df_view, x="dt", y="T", color='node_id' if 'node_id' in df_view.columns else None, title="Lịch sử Nhiệt độ")
                    fig_t.add_hline(y=t_max, line_dash="dash", line_color="red", annotation_text="MAX")
                    fig_t.add_hline(y=t_min, line_dash="dash", line_color="blue", annotation_text="MIN")
                    st.plotly_chart(fig_t, use_container_width=True)
                with c2:
                    fig_rh = px.line(df_view, x="dt", y="RH", color='node_id' if 'node_id' in df_view.columns else None, title="Lịch sử Độ ẩm")
                    # Mặc định chưa có ngưỡng RH thì để tự động
                    st.plotly_chart(fig_rh, use_container_width=True)
                
                with st.expander("Chi tiết bảng dữ liệu"): 
                    st.dataframe(df_view.drop(columns=['dt']), use_container_width=True)
        except Exception as e: st.error(str(e))

# ==================================================
# MODE 3: ADMIN
# ==================================================
def render_admin_page():
    st.markdown("### 🔐 CÀI ĐẶT HỆ THỐNG")
    settings = load_settings()
    
    if 'is_logged_in' not in st.session_state: st.session_state['is_logged_in'] = False
    if not st.session_state['is_logged_in']:
        pwd = st.text_input("Mật khẩu Admin:", type="password")
        if st.button("Đăng nhập"):
            if pwd == settings.get("admin_password", "admin"): st.session_state['is_logged_in'] = True; st.rerun()
            else: st.error("Sai mật khẩu")
        return

    if st.button("Đăng xuất"): st.session_state['is_logged_in'] = False; st.rerun()
    
    # CẤU HÌNH KÊNH CẢNH BÁO
    with st.expander("📡 1. Cấu hình Kênh Cảnh báo", expanded=False):
        with st.form("set_form"):
            c1, c2 = st.columns(2)
            with c1:
                en_tele = st.checkbox("Telegram", settings.get("enable_telegram", True))
                tele_ids = st.text_area("ID Telegram (Mỗi dòng 1 ID):", "\n".join(settings.get("telegram_ids", [])))
                tele_token = st.text_input("Token Bot:", value=settings.get("telegram_token", ""), type="password")
            with c2:
                en_email = st.checkbox("Email", settings.get("enable_email", False))
                emails = st.text_area("Email nhận (Mỗi dòng 1 Email):", "\n".join(settings.get("email_recipients", [])))
                email_s = st.text_input("Email gửi:", value=settings.get("email_sender", ""))
                email_p = st.text_input("Mật khẩu ứng dụng:", value=settings.get("email_password", ""), type="password")
            
            en_desk = st.checkbox("Desktop Notify", settings.get("enable_desktop", True))
            
            if st.form_submit_button("Lưu cấu hình kênh"):
                settings.update({
                    "enable_telegram": en_tele, 
                    "telegram_ids": [x.strip() for x in tele_ids.split('\n') if x.strip()],
                    "telegram_token": tele_token,
                    "enable_email": en_email, 
                    "email_recipients": [x.strip() for x in emails.split('\n') if x.strip()],
                    "email_sender": email_s,
                    "email_password": email_p,
                    "enable_desktop": en_desk
                })
                save_settings(settings)
                st.success("Đã lưu kênh cảnh báo!")

    st.divider()

    # CẤU HÌNH NGƯỠNG RIÊNG TỪNG KHO
    st.subheader("🎚️ Cấu hình Ngưỡng Cảnh báo (Từng kho)")
    
    # Mapping tên hiển thị sang ID hệ thống
    node_options = {"Kho 1": "node_1", "Kho 2": "node_2", "Kho 3 (Dự phòng)": "node_3"}
    selected_name = st.selectbox("Chọn kho để cài đặt:", list(node_options.keys()))
    target_node = node_options[selected_name]

    # Tạo key riêng
    key_t_max = f"{target_node}_t_max"
    key_t_min = f"{target_node}_t_min"
    key_rh_max = f"{target_node}_rh_max"
    key_rh_min = f"{target_node}_rh_min"

    with st.form("threshold_form"):
        st.info(f"Đang cài đặt cho: **{selected_name} ({target_node})**")
        c1, c2 = st.columns(2)
        with c1:
            # Lấy giá trị riêng của node, nếu ko có thì lấy giá trị mặc định chung
            new_t_max = st.number_input("Nhiệt độ MAX (°C):", value=safe_float(settings.get(key_t_max, settings.get("t_max", 34.5))))
            new_t_min = st.number_input("Nhiệt độ MIN (°C):", value=safe_float(settings.get(key_t_min, settings.get("t_min", 18.5))))
        with c2:
            new_rh_max = st.number_input("Độ ẩm MAX (%):", value=safe_float(settings.get(key_rh_max, settings.get("rh_max", 59.0))))
            new_rh_min = st.number_input("Độ ẩm MIN (%):", value=safe_float(settings.get(key_rh_min, settings.get("rh_min", 31.0))))
        
        if st.form_submit_button(f"💾 LƯU NGƯỠNG CHO {selected_name.upper()}"):
            settings[key_t_max] = new_t_max
            settings[key_t_min] = new_t_min
            settings[key_rh_max] = new_rh_max
            settings[key_rh_min] = new_rh_min
            
            save_settings(settings)
            st.success(f"Đã cập nhật ngưỡng riêng cho {selected_name}!")
# ================= MAIN NAV =================
with st.sidebar:
    st.title("🎛️ MENU")
    app_mode = st.radio("Chức năng:", ["🔴 GIÁM SÁT", "🔵 TRA CỨU", "⚙️ ADMIN"], index=0)
    st.markdown("---")
    selected_node = st.selectbox("📍 Vị trí:", ["Tất cả", "Kho 1", "Kho 2"])
    if app_mode == "🔴 GIÁM SÁT":
        rt_range = st.radio("⏳ Phạm vi:", ["30 Phút", "1 Giờ", "6 Giờ", "24 Giờ", "1 Tuần", "1 Tháng"], index=0)

settings = load_settings()
T_MAX_DYN = safe_float(settings.get("t_max", 34.5), 34.5)
T_MIN_DYN = safe_float(settings.get("t_min", 18.5), 18.5)
RH_MAX_DYN = safe_float(settings.get("rh_max", 59.0), 59.0)
RH_MIN_DYN = safe_float(settings.get("rh_min", 31.0), 31.0)

if app_mode == "⚙️ ADMIN": render_admin_page()
elif app_mode == "🔵 TRA CỨU": render_history_mode(selected_node, T_MIN_DYN, T_MAX_DYN)
else: render_realtime_mode(rt_range, selected_node, T_MIN_DYN, T_MAX_DYN, RH_MIN_DYN, RH_MAX_DYN)