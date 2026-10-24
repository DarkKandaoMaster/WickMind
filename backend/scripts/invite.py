"""账号角色与班级的命令行（阶段二：没有邀请码，老师账号 / 班级都在这里配）。

在 backend/ 目录下执行（数据库默认取 config/.env 的 DATABASE_URL，空则 data/wickmind.db；--db 覆盖）：

  python -m scripts.invite list-users [--role teacher|student]
  python -m scripts.invite set-role <username> teacher|student
  python -m scripts.invite set-name <username> <姓名>
  python -m scripts.invite create-class <班级名> --teacher <username>     # 打印新班级 id
  python -m scripts.invite list-classes
  python -m scripts.invite join-class <username> <class_id 或班级名>      # 学生入班（换班也用它）
  python -m scripts.invite leave-class <username>

  --db sqlite:///D:/Release/WickMind/data/wickmind-dev-8090.db   指定数据库（放在子命令前面）

阶段三再加 create / list / disable 邀请码。
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

ROLES = ("student", "teacher")


def _setup(db_url: str | None):
    from app.config import get_settings
    from app.db import base as dbbase

    if db_url:
        get_settings().database_url = db_url
    dbbase.init_db()  # 建表 + 补列（幂等）
    return dbbase.get_session_factory()()


def _user(db, username: str):
    from app.auth.service import find_user

    u = find_user(db, username)
    if u is None:
        raise SystemExit(f"没有用户 {username}")
    return u


def _class(db, key: str):
    from app.db.models import Class

    c = db.get(Class, key)
    if c is not None:
        return c
    rows = list(db.scalars(select(Class).where(Class.name == key)))
    if len(rows) == 1:
        return rows[0]
    if len(rows) > 1:
        raise SystemExit(f"有 {len(rows)} 个班级叫 {key}，请用班级 id（list-classes 查看）")
    raise SystemExit(f"没有班级 {key}")


def cmd_list_users(db, args) -> None:
    from app.db.models import Class, User

    stmt = select(User).order_by(User.created_at)
    if args.role:
        stmt = stmt.where(User.role == args.role)
    classes = {c.id: c.name for c in db.scalars(select(Class))}
    rows = list(db.scalars(stmt))
    print(f"{'用户名':<16}{'姓名':<12}{'角色':<10}{'班级':<16}注册时间（UTC）")
    for u in rows:
        print(f"{u.username:<16}{(u.display_name or '-'):<12}{(u.role or 'student'):<10}"
              f"{classes.get(u.class_id, '-') if u.class_id else '-':<16}{u.created_at:%Y-%m-%d %H:%M}")
    print(f"共 {len(rows)} 个账号")


def cmd_set_role(db, args) -> None:
    u = _user(db, args.username)
    u.role = args.role
    db.commit()
    print(f"{u.username} 的角色已设为 {args.role}")


def cmd_set_name(db, args) -> None:
    from app.auth.service import AuthError, normalize_display_name

    u = _user(db, args.username)
    try:
        u.display_name = normalize_display_name(args.name)
    except AuthError as e:
        raise SystemExit(e.message)
    db.commit()
    print(f"{u.username} 的姓名已设为 {u.display_name}")


def cmd_create_class(db, args) -> None:
    from app.config import get_settings
    from app.db.models import Class

    t = _user(db, args.teacher)
    if (t.role or "student") != "teacher":
        raise SystemExit(f"{t.username} 不是老师，先执行：python -m scripts.invite set-role {t.username} teacher")
    name = (args.name or "").strip()
    if not name or len(name) > 50:
        raise SystemExit("班级名要 1～50 个字")
    c = Class(name=name, teacher_id=t.id, pack_id=args.pack or get_settings().active_pack)
    db.add(c)
    db.commit()
    print(f"已建班级 {c.name}（老师 {t.username}，课程包 {c.pack_id}）")
    print(c.id)


def cmd_list_classes(db, args) -> None:
    from app.db.models import Class, User

    teachers = {u.id: u.username for u in db.scalars(select(User).where(User.role == "teacher"))}
    rows = list(db.scalars(select(Class).order_by(Class.created_at)))
    for c in rows:
        n = len(list(db.scalars(select(User.id).where(User.class_id == c.id, User.role == "student"))))
        print(f"{c.id}  {c.name}  老师 {teachers.get(c.teacher_id, c.teacher_id)}  课程包 {c.pack_id}  学生 {n} 人")
    print(f"共 {len(rows)} 个班级")


def cmd_join_class(db, args) -> None:
    u = _user(db, args.username)
    c = _class(db, args.klass)
    u.class_id = c.id
    db.commit()
    tip = "" if (u.role or "student") == "student" else "（注意：这是老师账号，班级视图只统计学生）"
    print(f"{u.username} 已加入班级 {c.name}{tip}")


def cmd_leave_class(db, args) -> None:
    u = _user(db, args.username)
    u.class_id = None
    db.commit()
    print(f"{u.username} 已退出班级")


def main(argv: list[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(prog="python -m scripts.invite", description="账号角色与班级管理")
    ap.add_argument("--db", help="数据库 URL（默认 config/.env 的 DATABASE_URL）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list-users", help="列出账号")
    p.add_argument("--role", choices=ROLES)
    p.set_defaults(fn=cmd_list_users)

    p = sub.add_parser("set-role", help="设置角色")
    p.add_argument("username")
    p.add_argument("role", choices=ROLES)
    p.set_defaults(fn=cmd_set_role)

    p = sub.add_parser("set-name", help="设置姓名")
    p.add_argument("username")
    p.add_argument("name")
    p.set_defaults(fn=cmd_set_name)

    p = sub.add_parser("create-class", help="建班级（老师账号）")
    p.add_argument("name")
    p.add_argument("--teacher", required=True)
    p.add_argument("--pack", help="课程包 id（默认 active_pack）")
    p.set_defaults(fn=cmd_create_class)

    p = sub.add_parser("list-classes", help="列出班级")
    p.set_defaults(fn=cmd_list_classes)

    p = sub.add_parser("join-class", help="学生入班 / 换班")
    p.add_argument("username")
    p.add_argument("klass", metavar="class", help="班级 id 或班级名")
    p.set_defaults(fn=cmd_join_class)

    p = sub.add_parser("leave-class", help="退出班级")
    p.add_argument("username")
    p.set_defaults(fn=cmd_leave_class)

    args = ap.parse_args(argv)
    db = _setup(args.db)
    try:
        args.fn(db, args)
    finally:
        db.close()


if __name__ == "__main__":
    main()
