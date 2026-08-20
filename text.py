import os

import pymysql

conn = pymysql.connect(host="localhost", port=3306,
                       user="root", password=os.getenv("DB_PASS", "CHANGE_ME"),
                       database="demo01", charset="utf8mb4")


def con_my_sql(sql_code, params=None):
    """
    执行SQL语句并返回cursor对象

    Args:
        sql_code: SQL语句字符串
        params: 可选的参数（元组或列表，用于参数化查询）

    Returns:
        cursor对象,可以调用fetchall()等方法
    """
    try:
        conn.ping(reconnect=True)  # 保证数据库连接正常
        print(f"[DEBUG] 原始SQL: {repr(sql_code)}")
        print(f"[DEBUG] 接收到的params: {params}, 类型: {type(params)}")

        # 通过游标对象对数据库服务器发出SQL语句
        cursor = conn.cursor(pymysql.cursors.DictCursor)  # 返回数据是字典形式，而不是数组

        # 执行SQL语句
        if params is not None:
            # 如果提供了参数，使用参数化查询
            # 确保params是元组或列表
            if not isinstance(params, (tuple, list)):
                params = (params,)

            # 验证占位符数量与参数数量是否匹配
            placeholder_count = sql_code.count('%s')
            param_count = len(params)

            print(f"[DEBUG] 处理后的Params: {params}, 类型: {type(params)}")
            print(f"[DEBUG] 占位符数量: {placeholder_count}, 参数数量: {param_count}")

            if placeholder_count != param_count:
                error_msg = f"SQL占位符数量({placeholder_count})与参数数量({param_count})不匹配！SQL: {sql_code[:100]}..., Params: {params}"
                print(f"[DEBUG] ❌ {error_msg}")
                raise ValueError(error_msg)

            # 使用repr避免格式化字符串问题
            print("[DEBUG] 准备执行: cursor.execute(" + repr(sql_code) + ", " + repr(params) + ")")
            # 使用参数化查询执行SQL
            cursor.execute(sql_code, params)
            print("[DEBUG] SQL执行成功")
        else:
            # 没有参数，直接执行
            print(f"[DEBUG] 无参数,直接执行SQL")
            cursor.execute(sql_code)

        # 提交事务（对于INSERT、UPDATE、DELETE操作）
        if sql_code.strip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')):
            conn.commit()

        # 注意：不关闭连接，因为返回的cursor还需要使用
        # 如果关闭连接，cursor.fetchall()会失败
        return cursor  # 返回cursor对象

    except pymysql.MySQLError as err_message:
        # 回滚
        conn.rollback()
        print(f"数据库操作错误: {err_message}")
        # 抛出异常，而不是返回元组，让调用者处理异常
        raise err_message