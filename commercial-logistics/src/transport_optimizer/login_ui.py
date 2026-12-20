"""
登录界面组件
使用Streamlit实现简单的用户登录功能
"""
import streamlit as st

# 处理导入问题
try:
    from .user_config import UserConfig
except ImportError:
    from src.transport_optimizer.user_config import UserConfig


def show_login_page():
    """显示登录页面"""
    # 登录页面样式
    st.markdown("""
    <style>
    .login-container {
        max-width: 400px;
        margin: 0 auto;
        padding: 2rem;
        background: linear-gradient(135deg, rgba(0, 181, 226, 0.1), white);
        border-radius: 15px;
        box-shadow: 0 4px 12px rgba(0, 181, 226, 0.2);
        border: 1px solid rgba(0, 181, 226, 0.3);
    }
    
    .login-title {
        color: rgb(0, 89, 156);
        font-size: 2rem;
        font-weight: 700;
        text-align: center;
        margin-bottom: 1rem;
        text-shadow: 2px 2px 4px rgba(0,0,0,0.1);
    }
    
    .login-subtitle {
        color: rgb(0, 181, 226);
        font-size: 1rem;
        text-align: center;
        margin-bottom: 2rem;
        font-weight: 400;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # 页面标题
    st.markdown('<h1 class="login-title">🔐 用户登录</h1>', unsafe_allow_html=True)
    st.markdown('<p class="login-subtitle">请输入您的用户名和密码</p>', unsafe_allow_html=True)
    
    # 创建居中的登录容器
    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col2:
        with st.container():
            st.markdown('<div class="login-container">', unsafe_allow_html=True)
            
            # 登录表单
            with st.form("login_form", clear_on_submit=False):
                st.markdown("### 🔑 登录信息")
                
                username = st.text_input(
                    "用户名",
                    placeholder="请输入用户名",
                    help="请输入您的用户名"
                )
                
                password = st.text_input(
                    "密码",
                    type="password",
                    placeholder="请输入密码",
                    help="请输入您的密码"
                )
                
                col_left, col_right = st.columns(2)
                
                with col_left:
                    login_button = st.form_submit_button(
                        "🚀 登录",
                        type="primary",
                        use_container_width=True
                    )
                
                with col_right:
                    # 显示默认账户信息按钮
                    show_default_info = st.form_submit_button(
                        "ℹ️ 默认账户",
                        use_container_width=True
                    )
            
            # 处理登录逻辑
            if login_button:
                if username and password:
                    user_config = UserConfig()
                    
                    if user_config.authenticate(username, password):
                        # 登录成功，保存到session state
                        st.session_state.logged_in = True
                        st.session_state.username = username
                        st.session_state.user_info = user_config.get_user_info(username)
                        
                        st.success(f"🎉 欢迎回来, {username}!")
                        st.balloons()
                        
                        # 重新运行应用以显示主界面
                        st.rerun()
                    else:
                        st.error("❌ 用户名或密码错误，请重试")
                else:
                    st.error("❌ 请输入用户名和密码")
            
            # 显示默认账户信息
            if show_default_info:
                st.info("未随代码包提供默认账号，请先在本地配置用户后登录。")
            
            st.markdown('</div>', unsafe_allow_html=True)
    
    # 页面底部提示
    st.markdown("---")
    st.markdown("""
    <div style='text-align: center; color: rgb(0, 89, 156); padding: 1rem;'>
        <p>💡 <b>温馨提示:</b> 首次使用请使用默认管理员账户登录</p>
        <p>🔒 用户信息将安全存储在本地配置文件中</p>
    </div>
    """, unsafe_allow_html=True)


def show_user_management():
    """显示用户管理界面（可选功能）"""
    if not st.session_state.get('logged_in', False):
        return
    
    user_info = st.session_state.get('user_info', {})
    if user_info.get('role') != 'admin':
        st.warning("⚠️ 您没有权限访问用户管理功能")
        return
    
    st.header("👥 用户管理")
    
    # 用户管理选项卡
    tab1, tab2, tab3 = st.tabs(["📋 用户列表", "➕ 添加用户", "🔐 修改密码"])
    
    user_config = UserConfig()
    
    with tab1:
        st.subheader("📋 现有用户列表")
        users = user_config.list_users()
        
        if users:
            import pandas as pd
            df_users = pd.DataFrame.from_dict(users, orient='index')
            df_users = df_users.reset_index()
            df_users = df_users.rename(columns={'index': '用户名'})
            
            # 选择需要显示的列，避免重复
            display_columns = []
            if '用户名' in df_users.columns:
                display_columns.append('用户名')
            if 'role' in df_users.columns:
                display_columns.append('role')
            if 'created_at' in df_users.columns:
                display_columns.append('created_at')
            
            # 只保留需要的列
            df_display = df_users[display_columns].copy()
            
            # 重命名列
            column_mapping = {
                'role': '角色',
                'created_at': '创建时间'
            }
            df_display = df_display.rename(columns=column_mapping)
            
            st.dataframe(df_display, use_container_width=True, hide_index=True)
        else:
            st.info("📭 暂无用户")
    
    with tab2:
        st.subheader("➕ 添加新用户")
        
        with st.form("add_user_form"):
            new_username = st.text_input("新用户名", placeholder="请输入新用户名")
            new_password = st.text_input("密码", type="password", placeholder="请输入密码")
            new_role = st.selectbox("用户角色", ["user", "admin"], index=0)
            
            if st.form_submit_button("➕ 添加用户", type="primary"):
                if new_username and new_password:
                    if user_config.add_user(new_username, new_password, new_role):
                        st.success(f"✅ 用户 {new_username} 添加成功!")
                    else:
                        st.error("❌ 添加失败，用户名可能已存在")
                else:
                    st.error("❌ 请填写完整信息")
    
    with tab3:
        st.subheader("🔐 修改密码")
        
        with st.form("change_password_form"):
            target_username = st.selectbox(
                "选择用户",
                [st.session_state.username] + [u for u in user_config.list_users().keys() 
                                               if u != st.session_state.username]
            )
            old_password = st.text_input("当前密码", type="password", placeholder="请输入当前密码")
            new_password = st.text_input("新密码", type="password", placeholder="请输入新密码")
            confirm_password = st.text_input("确认新密码", type="password", placeholder="请再次输入新密码")
            
            if st.form_submit_button("🔐 修改密码", type="primary"):
                if old_password and new_password and confirm_password:
                    if new_password != confirm_password:
                        st.error("❌ 两次输入的新密码不一致")
                    else:
                        if user_config.change_password(target_username, old_password, new_password):
                            st.success(f"✅ 用户 {target_username} 密码修改成功!")
                        else:
                            st.error("❌ 密码修改失败，请检查当前密码是否正确")
                else:
                    st.error("❌ 请填写完整信息")


def show_logout_button():
    """显示登出按钮"""
    if st.session_state.get('logged_in', False):
        # 在侧边栏显示用户信息和登出按钮
        with st.sidebar:
            st.markdown("---")
            st.markdown("### 👤 用户信息")
            
            username = st.session_state.get('username', '')
            user_info = st.session_state.get('user_info', {})
            
            st.info(f"""
            **用户名:** {username}
            **角色:** {user_info.get('role', 'user')}
            **登录时间:** {user_info.get('created_at', '未知')}
            """)
            
            if st.button("🚪 登出", type="secondary", use_container_width=True):
                # 清除登录状态
                st.session_state.logged_in = False
                st.session_state.username = None
                st.session_state.user_info = None
                
                st.success("👋 已成功登出")
                st.rerun()


def check_login_status():
    """检查登录状态"""
    # 初始化登录状态
    if 'logged_in' not in st.session_state:
        st.session_state.logged_in = False
        st.session_state.username = None
        st.session_state.user_info = None
    
    return st.session_state.get('logged_in', False)
