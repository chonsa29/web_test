from flask import Flask
from flask import render_template, redirect, request, g, abort
import sqlite3
from flask_login import UserMixin, LoginManager, login_required, login_user, logout_user, current_user
import os
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from flask import jsonify

DATABASE = "flashmemo.db"

app = Flask(__name__)
app.secret_key = os.urandom(24)
login_manager = LoginManager()
login_manager.init_app(app)

class User(UserMixin):
    def __init__(self, userid):
        self.id = userid

@login_manager.user_loader
def load_user(userid):
    return User(userid)
@login_manager.unauthorized_handler
def unauthorized():
    return redirect("/login")
    

@app.route("/signup", methods=["GET", "POST"])
def signup():
    error_message = ""
    userid = ""

    if request.method == "POST":
        userid = request.form.get("userid", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        #  idとパスワード認証
        if not userid or not password or not confirm_password:
            error_message = "全ての項目を入力してください。"

        # パスワード確認
        elif password != confirm_password:
            error_message = "パスワードが一致しません。"

        else:
            db = get_db()

            # ユーザ存在確認
            user = db.execute(
                "SELECT * FROM user WHERE userid = ?",
                (userid,)
            ).fetchone()

            if user:
                error_message = "すでに使用中のIDです。"

            else:
                # パスワードハッシング
                hashed_password = generate_password_hash(password)

                db.execute(
                    "INSERT INTO user (userid, password) VALUES (?, ?)",
                    (userid, hashed_password)
                )
                db.commit()

                return redirect("/login")

    return render_template(
        "signup.html",
        error_message=error_message,
        userid=userid
    )


@app.route("/logout")
def logout():
    logout_user()
    return redirect("/login")

@app.route("/login", methods=["GET", "POST"])
def login():
    error_message = ""
    userid = ""

    if request.method == "POST":
        userid = request.form.get("userid", "").strip()
        password = request.form.get("password", "")

        # id,password 確認
        if not userid and not password:
            error_message = "IDとパスワードを入力してください。"

        elif not userid:
            error_message = "IDを入力してください。"

        elif not password:
            error_message = "パスワードを入力してください。"

        else:
            db = get_db()
            user = db.execute(
                "SELECT * FROM user WHERE userid = ?",
                (userid,)
            ).fetchone()

            # ユーザ存在確認
            if not user:
                error_message = "存在しないユーザーです。"

            # パスワード確認
            elif not check_password_hash(user["password"], password):
                error_message = "パスワードが正しくありません。"

            else:
                user_obj = User(userid)
                login_user(user_obj)
                return redirect("/")

    return render_template(
        "login.html",
        error_message=error_message,
        userid=userid
    )

@app.route("/")
@login_required
def index():
    db = get_db()

    # ページネーション設定
    per_page = 6
    page = request.args.get("page", 1, type=int)
    page = max(1, page)
    
    # カテゴリー設定
    category = request.args.get("category", "all")

    if category not in ["all", "notice", "free", "question"]:
        category = "all"

    # 検索条件
    keyword = request.args.get("q", "").strip()
    search_type = request.args.get("search_type", "all")

    if search_type not in ["all", "title", "body"]:
        search_type = "all"

    # SQL検索条件
    conditions = []
    params = []

    # カテゴリー条件
    if category != "all":
        conditions.append("category = ?")
        params.append(category)

    # キーワード検索条件
    if keyword:
        search_pattern = f"%{keyword}%"

        if search_type == "all":
            conditions.append("(title LIKE ? OR body LIKE ?)")
            params.extend([search_pattern, search_pattern])

        elif search_type == "title":
            conditions.append("title LIKE ?")
            params.append(search_pattern)

        elif search_type == "body":
            conditions.append("body LIKE ?")
            params.append(search_pattern)

    # WHERE句の作成
    where_clause = ""

    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    # 検索結果の件数
    total_count = db.execute(
        f"SELECT COUNT(*) FROM memo {where_clause}",
        params
    ).fetchone()[0]

    # ページ数
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    page = min(page, total_pages)

    offset = (page - 1) * per_page


    # ページ番号の表示範囲
    if page <= 4:
        start_page = 1
        end_page = min(5, total_pages)
    else:
        start_page = page
        end_page = min(page + 3, total_pages)

    if end_page == total_pages:
        start_page = max(1, total_pages - 4)
        
    userid = current_user.get_id()

    memolist = db.execute(
        f"""
        SELECT
            memo.*,

            (
                SELECT COUNT(*)
                FROM comment
                WHERE comment.memo_id = memo.id
            ) AS comment_count,

            (
                SELECT COUNT(*)
                FROM memo_like
                WHERE memo_like.memo_id = memo.id
            ) AS like_count,

            EXISTS (
                SELECT 1
                FROM memo_like
                WHERE memo_like.memo_id = memo.id
                AND memo_like.userid = ?
            ) AS is_liked

        FROM memo
        {where_clause}
        ORDER BY memo.id DESC
        LIMIT ? OFFSET ?
        """,
        [userid] + params + [per_page, offset]
    ).fetchall()

    return render_template(
        "index.html",
        memolist=memolist,
        page=page,
        total_pages=total_pages,
        keyword=keyword,
        search_type=search_type,
        total_count=total_count,
        category=category,
        start_page=start_page,
        end_page=end_page
    )

@app.route("/<id>/edit", methods=["GET","POST"])
@login_required
def edit(id):
    if request.method == "POST":
        title = request.form.get("title")
        body = request.form.get("body")
        db = get_db()
        db.execute("UPDATE memo SET title = ?, body = ? WHERE id = ?", (title, body, id))
        db.commit()
        return redirect("/")

    post = get_db().execute(
        "SELECT * FROM memo WHERE id = ?", (id,)
    ).fetchone()

    if post is None: 
        abort(404)
    
    if post["userid"] != current_user.get_id():
        abort(403)

    return render_template("edit.html", post=post)

@app.route("/<id>/delete", methods=["GET","POST"])
@login_required
def delete(id):
    if request.method == "POST":
        db = get_db()
        db.execute("DELETE FROM memo WHERE id = ?", (id,))
        db.commit()
        return redirect("/")

    post = get_db().execute(
        "SELECT * FROM memo WHERE id = ?", (id,)
    ).fetchone()

    if post is None:
        abort(404)  
    
    userid = current_user.get_id()

    if post["userid"] != userid and userid != "admin1":
        abort(403)

    return render_template("delete.html", post=post)


@app.route("/register", methods=["GET", "POST"])
@login_required
def register():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        userid = current_user.get_id()
        category = request.form.get("category", "free")

        # カテゴリーのチェック
        if category not in ["notice", "free", "question"]:
            category = "free"

        # お知らせはadmin1のみ投稿可能
        if category == "notice" and userid != "admin1":
            abort(403)

        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        db = get_db()
        db.execute(
            """
            INSERT INTO memo (title, body, userid, created_at, category)
            VALUES (?, ?, ?, ?, ?)
            """,
            (title, body, userid, created_at, category)
        )
        db.commit()

        return redirect("/")

    return render_template("register.html")


@app.route("/<int:id>")
@login_required
def detail(id):
    db = get_db()

    userid = current_user.get_id()

    post = db.execute(
        """
        SELECT
            memo.*,

            (
                SELECT COUNT(*)
                FROM memo_like
                WHERE memo_like.memo_id = memo.id
            ) AS like_count,

            EXISTS (
                SELECT 1
                FROM memo_like
                WHERE memo_like.memo_id = memo.id
                AND memo_like.userid = ?
            ) AS is_liked

        FROM memo
        WHERE memo.id = ?
        """,
        (userid, id)
    ).fetchone()

    if post is None:
        return "メモが見つかりません。", 404

    # コメント一覧を取得
    comments = db.execute(
        """
        SELECT
            comment.*,

            (
                SELECT COUNT(*)
                FROM comment_like
                WHERE comment_like.comment_id = comment.id
            ) AS like_count,

            EXISTS (
                SELECT 1
                FROM comment_like
                WHERE comment_like.comment_id = comment.id
                AND comment_like.userid = ?
            ) AS is_liked

        FROM comment
        WHERE comment.memo_id = ?
        ORDER BY comment.id ASC
        """,
        (userid, id)
    ).fetchall()

    return render_template(
        "detail.html",
        post=post,
        comments=comments
    )


@app.route("/<int:id>/comment", methods=["POST"])
@login_required
def add_comment(id):
    db = get_db()

    # 投稿の存在確認
    post = db.execute(
        "SELECT * FROM memo WHERE id = ?",
        (id,)
    ).fetchone()

    if post is None:
        return "メモが見つかりません。", 404

    # コメント内容を取得
    body = request.form.get("body", "").strip()

    # 空のコメントは登録しない
    if not body:
        return redirect(f"/{id}")

    # 投稿者と作成日時を取得
    userid = current_user.get_id()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # コメントを登録
    db.execute(
        """
        INSERT INTO comment (memo_id, userid, body, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (id, userid, body, created_at)
    )

    db.commit()

    return redirect(f"/{id}")



@app.route("/comment/<int:comment_id>/delete", methods=["POST"])
@login_required
def delete_comment(comment_id):
    db = get_db()

    # コメントを取得
    comment = db.execute(
        "SELECT * FROM comment WHERE id = ?",
        (comment_id,)
    ).fetchone()

    if comment is None:
        abort(404)

    # 削除権限の確認
    userid = current_user.get_id()

    if comment["userid"] != userid and userid != "admin1":
        abort(403)

    # 投稿IDを保存
    memo_id = comment["memo_id"]

    # コメントを削除
    db.execute(
        "DELETE FROM comment WHERE id = ?",
        (comment_id,)
    )

    db.commit()

    return redirect(f"/{memo_id}")

@app.route("/comment/<int:comment_id>/edit", methods=["POST"])
@login_required
def edit_comment(comment_id):
    db = get_db()

    comment = db.execute(
        "SELECT * FROM comment WHERE id = ?",
        (comment_id,)
    ).fetchone()

    if comment is None:
        abort(404)

    # 本人確認
    if comment["userid"] != current_user.get_id():
        abort(403)

    body = request.form.get("body", "").strip()

    if not body:
        return redirect(f"/{comment['memo_id']}")

    db.execute(
        "UPDATE comment SET body = ? WHERE id = ?",
        (body, comment_id)
    )

    db.commit()

    return redirect(f"/{comment['memo_id']}")

@app.route("/<int:id>/like", methods=["POST"])
@login_required
def toggle_memo_like(id):
    db = get_db()

    # 投稿の存在確認
    memo = db.execute(
        "SELECT id FROM memo WHERE id = ?",
        (id,)
    ).fetchone()

    if memo is None:
        abort(404)

    userid = current_user.get_id()

    # 既にいいねを押したかどうか確認
    existing_like = db.execute(
        """
        SELECT id
        FROM memo_like
        WHERE memo_id = ? AND userid = ?
        """,
        (id, userid)
    ).fetchone()

    if existing_like:
        # 既にいいねを押した場合は削除
        db.execute(
            """
            DELETE FROM memo_like
            WHERE memo_id = ? AND userid = ?
            """,
            (id, userid)
        )
    else:
        # いいねを登録
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        db.execute(
            """
            INSERT INTO memo_like (memo_id, userid, created_at)
            VALUES (?, ?, ?)
            """,
            (id, userid, created_at)
        )

    db.commit()

    return redirect(f"/{id}")

@app.route("/comment/<int:comment_id>/like", methods=["POST"])
@login_required
def toggle_comment_like(comment_id):
    db = get_db()

    # コメントの存在確認
    comment = db.execute(
        "SELECT id, memo_id FROM comment WHERE id = ?",
        (comment_id,)
    ).fetchone()

    if comment is None:
        abort(404)

    userid = current_user.get_id()

    # 既にいいねを押したかどうか確認
    existing_like = db.execute(
        """
        SELECT id
        FROM comment_like
        WHERE comment_id = ? AND userid = ?
        """,
        (comment_id, userid)
    ).fetchone()

    if existing_like:
        # いいね取消
        db.execute(
            """
            DELETE FROM comment_like
            WHERE comment_id = ? AND userid = ?
            """,
            (comment_id, userid)
        )
    else:
        # いいねを登録
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        db.execute(
            """
            INSERT INTO comment_like (comment_id, userid, created_at)
            VALUES (?, ?, ?)
            """,
            (comment_id, userid, created_at)
        )

    db.commit()

    return redirect(f"/{comment['memo_id']}")


if __name__ == "__main__":
    app.run()


#database
def connect_db():
    rv = sqlite3.connect(DATABASE)
    rv.row_factory = sqlite3.Row
    return rv

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)

        g.db.row_factory = sqlite3.Row

        # 外部キー制約を有効化
        g.db.execute("PRAGMA foreign_keys = ON")

    return g.db