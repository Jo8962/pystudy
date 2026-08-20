import os  # 用于处理文件路径，目录创建等相关操作
from datetime import datetime

import pymysql
import requests
from flask import Flask, render_template, request, session, redirect, url_for, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# 尝试使用项目已有的数据库封装；如不可用则使用内置实现
try:
    from text import con_my_sql as external_con_my_sql  # type: ignore
except Exception:
    external_con_my_sql = None
# ============ 环境配置（请在服务器上通过环境变量传入） ============
DB_HOST = os.getenv('DB_HOST', '47.108.210.181')
DB_NAME = os.getenv('DB_NAME', 'demo01')
DB_USER = os.getenv('DB_USER', 'root')  # 请改为真实用户名
DB_PASS = os.getenv('DB_PASS', '')  # 从环境变量 DB_PASS 读取，勿写入真实密码

AMAP_WEB_SERVICE_KEY = os.getenv('AMAP_WEB_SERVICE_KEY', '')  # 从环境变量读取，勿写入真实 Key
AMAP_API_BASE_URL = 'https://restapi.amap.com/v3'

app = Flask(__name__, template_folder='templates')
# Session 密钥务必从环境变量读取，勿硬编码真实密钥
app.secret_key = os.getenv('FLASK_SECRET', 'CHANGE_ME_RANDOM_STRING')

# ==================== 数据库简易封装（如 text.con_my_sql 不可用时） ====================
def _get_db_connection():
    return pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME,
        charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def con_my_sql(sql, params=None):
    """
    内置数据库执行器：
    - SELECT 返回可 .fetchall() 的结果对象
    - 其它语句执行后返回受影响行数
    """
    if external_con_my_sql:
        # 如果 text.con_my_sql 可用，优先使用
        return external_con_my_sql(sql, params or ())

    params = params or ()
    sql_lower = sql.strip().lower()
    try:
        with _get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                if sql_lower.startswith('select'):
                    rows = cur.fetchall()

                    class _Result:
                        def __init__(self, data):
                            self._data = data

                        def fetchall(self):
                            return self._data

                    return _Result(rows)
                else:
                    return cur.rowcount
    except Exception as e:
        # 在服务端日志打印，避免暴露细节到客户端
        print(f"[DB] 执行异常: {e}")
        raise

# 配置上传文件夹
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)  # 确认上传路径是否存在

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'mov', 'avi', 'webm'}


def allowed_file(filename):  # 检查文件是否符合上述类型
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def persist_trip_record(user_id):
    """
    从 request.form / request.files 读取并写入一条旅行记录（网页表单与小程序 uploadFile 共用）。
    返回 (True, None) 或 (False, error_message)。
    """
    title = request.form.get('title')
    destination = request.form.get('destination')
    start_time = request.form.get('start_time') or request.form.get('start_date') or None
    stop_time = request.form.get('stop_time') or request.form.get('end_date') or None
    feeling = request.form.get('feeling') or request.form.get('description') or None

    latitude_str = request.form.get('latitude')
    longitude_str = request.form.get('longitude')
    latitude = None
    longitude = None
    if latitude_str:
        try:
            latitude = float(latitude_str)
            if not (-90 <= latitude <= 90):
                latitude = None
        except (ValueError, TypeError):
            latitude = None
    if longitude_str:
        try:
            longitude = float(longitude_str)
            if not (-180 <= longitude <= 180):
                longitude = None
        except (ValueError, TypeError):
            longitude = None

    if not title:
        return False, '标题不能为空'

    media_path = None
    media_type = None
    file = request.files.get('img')
    if file and file.filename and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(save_path)
        media_path = f'uploads/{filename}'
        ext = filename.rsplit('.', 1)[-1].lower()
        media_type = 'image' if ext in ['jpg', 'jpeg', 'gif', 'png'] else 'video'

    if latitude and longitude:
        code = """INSERT INTO trips (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type, latitude, longitude)
                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""
        params = (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type, latitude, longitude)
    else:
        code = """INSERT INTO trips (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type)
                 VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"""
        params = (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type)

    if code.count('%s') != len(params):
        return False, '内部参数错误'

    try:
        con_my_sql(code, params)
        return True, None
    except Exception as e:
        return False, str(e)


def _serialize_trip_row(row):
    d = dict(row)
    for k in ('create_time', 'update_time', 'start_time', 'stop_time'):
        v = d.get(k)
        if v is not None and hasattr(v, 'isoformat'):
            d[k] = v.isoformat()
        elif v is not None:
            d[k] = str(v)
    if d.get('latitude') is not None:
        d['latitude'] = float(d['latitude'])
    if d.get('longitude') is not None:
        d['longitude'] = float(d['longitude'])
    if d.get('trip_id') is not None:
        d['trip_id'] = int(d['trip_id'])
    return d


# 初始时存储的用户，以字典
login_data = {'曾耀萱': '051030'}


# ==================== 高德地图API后端调用函数 ====================
def amap_geocode(address):
    """
    地理编码：根据地址获取经纬度（后端调用）

    Args:
        address: 地址字符串

    Returns:
        dict: 包含经纬度和地址信息的字典，失败返回None
    """
    if not AMAP_WEB_SERVICE_KEY or AMAP_WEB_SERVICE_KEY == 'your-web-service-key-here':
        print('警告：未配置高德地图Web服务Key')
        return None

    try:
        url = f'{AMAP_API_BASE_URL}/geocode/geo'
        params = {
            'key': AMAP_WEB_SERVICE_KEY,
            'address': address
        }
        response = requests.get(url, params=params, timeout=10)
        data = response.json()

        if data.get('status') == '1' and data.get('geocodes'):
            geocode = data['geocodes'][0]
            location = geocode['location'].split(',')
            return {
                'longitude': float(location[0]),
                'latitude': float(location[1]),
                'formatted_address': geocode.get('formatted_address', address),
                'province': geocode.get('province', ''),
                'city': geocode.get('city', ''),
                'district': geocode.get('district', '')
            }
        else:
            print(f'地理编码失败: {data.get("info", "未知错误")}')
            return None
    except Exception as e:
        print(f'地理编码异常: {str(e)}')
        return None


def amap_regeocode(longitude, latitude):
    """
    逆地理编码：根据经纬度获取地址（后端调用）

    Args:
        longitude: 经度
        latitude: 纬度

    Returns:
        dict: 包含地址信息的字典，失败返回None
    """
    if not AMAP_WEB_SERVICE_KEY or AMAP_WEB_SERVICE_KEY == 'your-web-service-key-here':
        print('警告：未配置高德地图Web服务Key')
        return None

    try:
        url = f'{AMAP_API_BASE_URL}/geocode/regeocode'
        params = {
            'key': AMAP_WEB_SERVICE_KEY,
            'location': f'{longitude},{latitude}',
            'radius': 1000,
            'extensions': 'all'
        }
        response = requests.get(url, params=params, timeout=10)
        data = response.json()

        if data.get('status') == '1' and data.get('regeocode'):
            regeocode = data['regeocode']
            address_component = regeocode.get('addressComponent', {})
            return {
                'formatted_address': regeocode.get('formatted_address', ''),
                'province': address_component.get('province', ''),
                'city': address_component.get('city', ''),
                'district': address_component.get('district', ''),
                'township': address_component.get('township', ''),
                'street': address_component.get('street', ''),
                'streetNumber': address_component.get('streetNumber', '')
            }
        else:
            print(f'逆地理编码失败: {data.get("info", "未知错误")}')
            return None
    except Exception as e:
        print(f'逆地理编码异常: {str(e)}')
        return None


def amap_search_place(keyword, city=None):
    """
    地点搜索：搜索POI（后端调用）

    Args:
        keyword: 搜索关键词
        city: 城市名称（可选）

    Returns:
        list: POI列表，失败返回空列表
    """
    if not AMAP_WEB_SERVICE_KEY or AMAP_WEB_SERVICE_KEY == 'your-web-service-key-here':
        print('警告：未配置高德地图Web服务Key')
        return []

    try:
        url = f'{AMAP_API_BASE_URL}/place/text'
        params = {
            'key': AMAP_WEB_SERVICE_KEY,
            'keywords': keyword,
            'types': '',  # 可以指定POI类型
            'city': city or '全国',
            'offset': 10,
            'page': 1,
            'extensions': 'all'
        }
        response = requests.get(url, params=params, timeout=10)
        data = response.json()

        if data.get('status') == '1' and data.get('pois'):
            pois = []
            for poi in data['pois']:
                location = poi['location'].split(',')
                pois.append({
                    'name': poi.get('name', ''),
                    'address': poi.get('address', ''),
                    'longitude': float(location[0]),
                    'latitude': float(location[1]),
                    'type': poi.get('type', ''),
                    'tel': poi.get('tel', '')
                })
            return pois
        else:
            print(f'地点搜索失败: {data.get("info", "未知错误")}')
            return []
    except Exception as e:
        print(f'地点搜索异常: {str(e)}')
        return []


# 登录面
@app.route('/')
def index_log():
    return render_template('log.html')


# 注册面
@app.route('/register')
def index_register():
    return render_template('register.html')


######################################高德后端路由
@app.route('/api/geocode', methods=['POST'])
def api_geocode():###后端的地理编码
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': '未登录'}), 401
    data=request.get_json()
    address = data.get('address',' ')

    if not address:
        return jsonify({'error':'地址不能为空'})

    result = amap_geocode(address)
    if result:
        return jsonify({'success': True, 'data': result})
    else:
        return jsonify({'success': False, 'error': '地理编码失败'})






@app.route('/api/regeocode', methods=['POST'])
def api_regeocode():
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': '未登录'}), 401
    data=request.get_json()
    longitude = data.get('longitude')
    latitude = data.get('latitude')


    if  longitude is None or latitude is None:
        return jsonify({'error':'经纬度不能为空'})

    result = amap_regeocode(longitude, latitude)
    if result:
        return jsonify({'success': True, 'data': result})
    else:
        return jsonify({'success': False, 'error': '逆地理编码失败'}), 500


@app.route('/api/search', methods=['POST'])
def api_search():
    """后端地点搜索API"""
    if 'user_id' not in session:
        return jsonify({'error': '未登录'}), 401

    data = request.get_json()
    keyword = data.get('keyword', '')
    city = data.get('city')

    if not keyword:
        return jsonify({'error': '搜索关键词不能为空'}), 400

    results = amap_search_place(keyword, city)
    return jsonify({'success': True, 'data': results})


##########################################################################
# 登录功能
@app.route('/log', methods=['POST'])
def log():
    username = request.form.get('username')
    password = request.form.get('pwd')

    code = "select * from login_user where username = %s"  # 参数化查询，不需要引号
    cursor_ans = con_my_sql(code, (username,))  # 执行语句，传递参数元组
    cursor_select = cursor_ans.fetchall()  # 查询结果.fetchall()获取查询结果的数据行

    if len(cursor_select) > 0:  # 结果长度大于0，说明有这个用户
        if check_password_hash(cursor_select[0]['password'], password):  # 用哈希表加密
            # 登录成功，设置Session通行证
            session['username'] = username
            session['user_id'] = cursor_select[0]['id']  # 在登陆处保存id不然提取不到
            # 跳转到欢迎页
            return redirect(url_for('welcome'))
        else:
            return 'error<a href = "/" > returnlog </a >'
    else:
        return '用户名或密码错误 <a href = "/"> returnlog </a >'


###注册功能#############################################################
@app.route('/register', methods=['POST'])
def register():
    username = request.form.get('username')
    password = request.form.get('pwd')

    ##验证要求密码不能小于六位
    if not password or len(password) < 6:
        return '密码长度不能少于6位 <a href="/register">return register</a>'

    # 判断
    code = "select * from login_user where username = %s"  # 参数化查询，使用%s而不是'%s'
    cursor_ans = con_my_sql(code, (username,))  # 执行语句，传递参数元组
    cursor_select = cursor_ans.fetchall()  # 查询结果.fetchall()获取查询结果的数据行

    if len(cursor_select) > 0:
        return '用户已存在<a href = "/" > returnlog </a >'
    else:
        code = "INSERT INTO `login_user` (`username`, `password`) VALUES (%s, %s)"  # 参数化查询，使用%s而不是'%s'
        password_hash = generate_password_hash(password)  # 将注册的密码做哈希处理
        con_my_sql(code, (username, password_hash))  # 传递参数元组
        return render_template('log.html', username=username)


####################旅游welcome功能
@app.route('/welcome', methods=['POST', 'GET'])  # 创建路由
def welcome():  # 在数据库中保存传入的数据
    # 检查用户是否登录 - 修复：'use_id' 应该是 'user_id'
    if 'user_id' not in session:
        return redirect(url_for('index_log'))

    if request.method == 'POST':
        print("=" * 50)
        print("接收到的表单数据：")
        print(f"所有表单字段: {list(request.form.keys())}")  # 修复：list[Any](request.form.key()) 语法错误
        for key, value in request.form.items():
            print(f"  {key}: {value}")
        print("=" * 50)

        # 获取表单数据
        title = request.form.get('title')
        destination = request.form.get('destination')
        # 兼容两种字段名：start_time/start_date, stop_time/end_date, feeling/description
        start_time = request.form.get('start_time') or request.form.get('start_date') or None
        stop_time = request.form.get('stop_time') or request.form.get('end_date') or None
        feeling = request.form.get('feeling') or request.form.get('description') or None

        # 获取经纬度并转换为浮点数
        latitude_str = request.form.get('latitude')
        longitude_str = request.form.get('longitude')
        latitude = None
        longitude = None

        # 验证并转换经纬度
        if latitude_str:
            try:
                latitude = float(latitude_str)
                # 验证纬度范围（-90 到 90）
                if not (-90 <= latitude <= 90):
                    latitude = None
                    print(f"警告：纬度值超出范围: {latitude_str}")
            except (ValueError, TypeError):
                latitude = None
                print(f"警告：无效的纬度值: {latitude_str}")

        if longitude_str:
            try:
                longitude = float(longitude_str)
                # 验证经度范围（-180 到 180）
                if not (-180 <= longitude <= 180):
                    longitude = None
                    print(f"警告：经度值超出范围: {longitude_str}")
            except (ValueError, TypeError):
                longitude = None
                print(f"警告：无效的经度值: {longitude_str}")

        print(f"处理后的数据：")
        print(f"  title: {title}")
        print(f"  destination: {destination}")
        print(f"  start_time: {start_time}")
        print(f"  stop_time: {stop_time}")
        print(f"  feeling: {feeling}")
        print(f"  latitude: {latitude}")
        print(f"  longitude: {longitude}")
        print("=" * 50)

        if not title:
            return '标题不能为空 <a href="/welcome">返回</a>'

        # 修复：session('user_id') 应该是 session.get('user_id')
        user_id = session.get('user_id')
        if not user_id:
            return redirect(url_for('index_log'))

        # 处理上传的文件（视频/图片）
        media_path = None
        media_type = None

        file = request.files.get('img')
        if file and file.filename and allowed_file(file.filename):
            filename = secure_filename(file.filename)  # 安全处理文件名
            save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)  # 拼接路径
            file.save(save_path)

            media_path = f'uploads/{filename}'  # 相对路径

            ext = filename.rsplit('.')[-1].lower()
            if ext in ['jpg', 'jpeg', 'gif', 'png']:
                media_type = 'image'
            else:
                media_type = 'video'

        # 写进数据库
        try:
            # 调试：打印所有变量的值
            print(f"\n[变量检查] 准备构建SQL参数:")
            print(f"  user_id: {user_id} (类型: {type(user_id)})")
            print(f"  title: {title} (类型: {type(title)})")
            print(f"  destination: {destination} (类型: {type(destination)})")
            print(f"  start_time: {start_time} (类型: {type(start_time)})")
            print(f"  stop_time: {stop_time} (类型: {type(stop_time)})")
            print(f"  feeling: {feeling} (类型: {type(feeling)})")
            print(f"  media_path: {media_path} (类型: {type(media_path)})")
            print(f"  media_type: {media_type} (类型: {type(media_type)})")
            print(f"  latitude: {latitude} (类型: {type(latitude)})")
            print(f"  longitude: {longitude} (类型: {type(longitude)})")

            # 根据是否有经纬度来构建不同的SQL语句
            if latitude and longitude:
                # 如果有经纬度，插入包含经纬度的完整数据
                code = """INSERT INTO trips (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type, latitude, longitude) 
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""
                params = (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type, latitude,
                          longitude)
            else:
                # 如果没有经纬度，不插入经纬度字段
                code = """INSERT INTO trips (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type) 
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"""
                params = (user_id, title, destination, start_time, stop_time, feeling, media_path, media_type)

            # 调试：打印构建的参数元组
            print(f"\n[参数构建] 构建的参数元组:")
            print(f"  参数数量: {len(params)}")
            print(f"  参数内容: {params}")
            for i, param in enumerate(params, 1):
                print(f"    参数{i}: {param} (类型: {type(param)})")

            # 验证参数数量
            placeholder_count = code.count('%s')
            param_count = len(params)

            print(f"\n[数据库操作] 准备执行SQL插入")
            print(f"[数据库操作] SQL占位符数量: {placeholder_count}")
            print(f"[数据库操作] 参数数量: {param_count}")
            print(f"[数据库操作] SQL: {code}")
            print(f"[数据库操作] 参数详情:")
            print(f"  - user_id: {user_id}")
            print(f"  - title: {title}")
            print(f"  - destination: {destination}")
            print(f"  - start_time: {start_time}")
            print(f"  - stop_time: {stop_time}")
            print(f"  - feeling: {feeling}")
            print(f"  - media_path: {media_path}")
            print(f"  - media_type: {media_type}")
            if latitude and longitude:
                print(f"  - latitude: {latitude}")
                print(f"  - longitude: {longitude}")
            print(f"[数据库操作] 完整参数元组: {params}")

            if placeholder_count != param_count:
                error_msg = f"SQL占位符数量({placeholder_count})与参数数量({param_count})不匹配！"
                print(f"❌ {error_msg}")
                return f'保存失败：{error_msg}<a href="/welcome">返回</a>'

            # 执行数据库操作
            con_my_sql(code, params)  # 将输入的数据保存到数据库中
            print(f"[数据库操作] ✅ SQL执行成功！")

            return redirect(url_for('trips'))  # 让浏览器跳转到trips的界面

        except Exception as e:
            import traceback
            error_detail = traceback.format_exc()
            print(f"\n❌ 数据库保存错误:")
            print(f"错误类型: {type(e).__name__}")
            print(f"错误信息: {str(e)}")
            print(f"详细堆栈:\n{error_detail}")
            # 简化错误信息显示
            error_msg = str(e).replace('<', '&lt;').replace('>', '&gt;')
            return f'保存失败：{error_msg}<br><a href="/welcome">返回</a>'

    # GET请求：返回添加旅行记录的界面
    username = session.get('username', '用户')
    # 尝试使用 trip_add.html，如果找不到就使用 welcome.html
    try:
        return render_template('trip_add.html', username=username)
    except Exception as e:
        # 如果找不到模板，使用 welcome.html 作为备用
        print(f"警告：无法加载 trip_add.html，使用 welcome.html 作为备用: {e}")
        return render_template('welcome.html', username=username)


#############################################################trip创立trips的路由让welcome能顺利跳转
@app.route('/trips', methods=['GET', 'POST'])
def trips():
    if 'username' not in session:
        return redirect(url_for('index_log'))

    user_id = session.get('user_id')
    code = "select * from trips where user_id = %s order by start_time DESC ,create_time DESC"
    cursor_ans = con_my_sql(code, (user_id,))
    cursor_select = cursor_ans.fetchall()
    return render_template('trips.html', trips=cursor_select)



####################删除功能的路由
@app.route('/delete_trip/<int:trip_id>', methods=['POST'])
def delete_trip(trip_id):
    """删除旅行记录"""
    print(f"\n[删除请求] 收到删除请求: trip_id={trip_id}")

    # 确保函数总是返回一个响应
    response = None

    try:
        # 检查用户是否登录
        if 'user_id' not in session:
            print(f"[删除请求] 用户未登录")
            response = jsonify({'success': False, 'error': '未登录'})
            return response

        user_id = session.get('user_id')
        print(f"[删除请求] 用户ID: {user_id}")

        # 验证 trip_id 和 user_id
        if not trip_id or not user_id:
            print(f"[删除请求] 参数错误: trip_id={trip_id}, user_id={user_id}")
            response = jsonify({'success': False, 'error': '参数错误'})
            return response

        # 先检查该记录是否属于当前用户
        try:
            print(f"[删除请求] 开始检查记录...")
            check_code = "SELECT * FROM trips WHERE trip_id = %s AND user_id = %s"
            check_cursor = con_my_sql(check_code, (trip_id, user_id))
            check_result = check_cursor.fetchall()

            print(f"[删除请求] 检查结果: 找到 {len(check_result)} 条记录")

            if len(check_result) == 0:
                print(f"[删除请求] 记录不存在或无权删除")
                response = jsonify({'success': False, 'error': '记录不存在或无权删除'}), 403
                return response


        except Exception as check_error:
            import traceback
            error_detail = traceback.format_exc()
            print(f"❌ 检查记录失败:")
            print(f"错误类型: {type(check_error).__name__}")
            print(f"错误信息: {str(check_error)}")
            print(f"详细堆栈:\n{error_detail}")
            response = jsonify({'success': False, 'error': '检查记录失败，请稍后重试'}), 500
            return response

        # 删除记录
        try:
            print(f"[删除请求] 开始执行删除操作...")
            delete_code = "DELETE FROM trips WHERE trip_id = %s AND user_id = %s"
            result = con_my_sql(delete_code, (trip_id, user_id))

            # 验证删除操作是否成功
            if result is None:
                print(f"⚠️ 警告：删除操作返回 None")
                return jsonify({'success': False, 'error': '删除操作失败，请稍后重试'}), 500

            print(f"✅ 成功删除旅行记录: trip_id={trip_id}, user_id={user_id}")
            response = jsonify({'success': True, 'message': '删除成功'})
            return response


        except Exception as delete_error:##捕获删除操作的异常
            import traceback
            error_detail = traceback.format_exc()
            print(f"❌ 删除记录失败:")
            print(f"错误类型: {type(delete_error).__name__}")
            print(f"错误信息: {str(delete_error)}")
            print(f"详细堆栈:\n{error_detail}")
            response = jsonify({'success': False, 'error': '删除操作失败，请稍后重试'}), 500
            return response

    except BaseException as e:
        # 捕获所有异常（包括 SystemExit, KeyboardInterrupt 等）
        import traceback
        error_detail = traceback.format_exc()
        print(f"❌ 删除旅行记录异常:")
        print(f"错误类型: {type(e).__name__}")
        print(f"错误信息: {str(e)}")
        print(f"详细堆栈:\n{error_detail}")
        # 确保返回JSON格式，不暴露详细错误信息给用户
        response = jsonify({'success': False, 'error': '删除失败，请稍后重试'}), 500
        return response

    # 最后的保护：确保函数总是返回一个值（理论上不应该执行到这里）
    if response is None:
        print(f"⚠️ 警告：delete_trip 函数执行到了未预期的路径，response 为 None")
        response = jsonify({'success': False, 'error': '未知错误，请稍后重试'}), 500

    return response


#############################################################数据导出接口
@app.route('/Dump20251126', methods=['GET', 'POST'])
def dump_data():
    """数据导出接口 - 导出当前用户的所有旅行记录"""
    try:
        # 检查用户是否登录
        if 'user_id' not in session:
            return jsonify({
                'success': False,
                'error': '未登录',
                'message': '请先登录后再导出数据'
            }), 401

        user_id = session.get('user_id')
        username = session.get('username', '未知用户')

        print(f"\n[数据导出] 用户 {username} (ID: {user_id}) 请求导出数据")

        # 查询用户的所有旅行记录
        try:
            query_code = """
                SELECT 
                    trip_id,
                    title,
                    destination,
                    start_time,
                    stop_time,
                    feeling,
                    description,
                    media_path,
                    media_type,
                    latitude,
                    longitude,
                    create_time,
                    update_time
                FROM trips 
                WHERE user_id = %s 
                ORDER BY create_time DESC
            """
            cursor = con_my_sql(query_code, (user_id,))
            trips = cursor.fetchall()

            # 转换数据格式（处理日期时间等）
            export_data = []
            for trip in trips:
                trip_dict = dict(trip)  # 已经是字典格式

                # 处理日期时间格式（转换为字符串）
                date_fields = ['create_time', 'update_time', 'start_time', 'stop_time']
                for field in date_fields:
                    if trip_dict.get(field):
                        value = trip_dict[field]
                        if hasattr(value, 'isoformat'):
                            trip_dict[field] = value.isoformat()
                        else:
                            trip_dict[field] = str(value)

                # 处理数值类型（确保是Python原生类型）
                if trip_dict.get('latitude') is not None:
                    trip_dict['latitude'] = float(trip_dict['latitude'])
                if trip_dict.get('longitude') is not None:
                    trip_dict['longitude'] = float(trip_dict['longitude'])
                if trip_dict.get('trip_id'):
                    trip_dict['trip_id'] = int(trip_dict['trip_id'])
                if trip_dict.get('user_id'):
                    trip_dict['user_id'] = int(trip_dict['user_id'])

                export_data.append(trip_dict)

            # 构建导出响应
            export_result = {
                'success': True,
                'export_time': datetime.now().isoformat(),
                'user_info': {
                    'user_id': user_id,
                    'username': username
                },
                'total_records': len(export_data),
                'data': export_data
            }

            print(f"[数据导出] 成功导出 {len(export_data)} 条记录")

            # 根据请求参数返回不同格式
            if request.method == 'GET' and request.args.get('format') == 'download':
                # 返回JSON格式（用于下载文件）
                response = jsonify(export_result)
                filename = f'travel_dump_{username}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
                response.headers['Content-Disposition'] = f'attachment; filename={filename}'
                response.headers['Content-Type'] = 'application/json; charset=utf-8'
                return response
            else:
                # 返回JSON格式（用于API调用）
                return jsonify(export_result)

        except Exception as query_error:
            import traceback
            error_detail = traceback.format_exc()
            print(f"❌ 查询数据失败:")
            print(f"错误类型: {type(query_error).__name__}")
            print(f"错误信息: {str(query_error)}")
            print(f"详细堆栈:\n{error_detail}")
            return jsonify({
                'success': False,
                'error': '查询数据失败，请稍后重试'
            }), 500

    except Exception as e:
        # 捕获所有未预期的错误
        import traceback
        error_detail = traceback.format_exc()
        print(f"❌ 数据导出异常:")
        print(f"错误类型: {type(e).__name__}")
        print(f"错误信息: {str(e)}")
        print(f"详细堆栈:\n{error_detail}")
        return jsonify({
            'success': False,
            'error': '导出失败，请稍后重试'
        }), 500

if __name__ == '__main__':
    host = os.getenv('FLASK_HOST', '0.0.0.0')
    port = int(os.getenv('FLASK_PORT', '5000'))
    debug = os.getenv('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(host=host, port=port, debug=debug)
