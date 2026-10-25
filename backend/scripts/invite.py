"""邀请码、账号角色与班级的命令行。

阶段三起注册必须带邀请码：第一个老师账号用 `create --role teacher` 出码，老师注册后在老师页建班级、生成学生码，
或者这里 `create --role student --class <班级>`。

在 backend/ 目录下执行（数据库默认取 config/.env 的 DATABASE_URL，空则 data/wickmind.db；--db 覆盖）：

  python -m scripts.invite create --role teacher [--note 老师] [--max-uses 1] [--expires-days N]   # 打印老师码
  python -m scripts.invite create --role student --class <class_id 或班级名> [--max-uses 300] [--expires-days N] [--note 文本]
  python -m scripts.invite list-invites [--class <class_id 或班级名>] [--all]   # 默认只列能用的（未禁用、未用完、未过期）
  python -m scripts.invite disable-invite <code>

  python -m scripts.invite list-users [--role teacher|student]
  python -m scripts.invite set-role <username> teacher|student
  python -m scripts.invite set-name <username> <姓名>
  python -m scripts.invite set-password <username> <新密码>
  python -m scripts.invite create-class <班级名> --teacher <username>     # 打印新班级 id
  python -m scripts.invite list-classes
  python -m scripts.invite join-class <username> <class_id 或班级名>      # 学生入班（换班也用它）
  python -m scripts.invite leave-class <username>

  --db sqlite:///D:/Release/WickMind/data/wickmind-dev-8090.db   指定数据库（放在子命令前面）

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


def cmd_set_password(db, args) -> None:
    """重置密码（忘记密码没有自助找回，由管理员命令行改），顺带注销该账号所有登录态。"""
    from sqlalchemy import delete

    from app.auth.passwords import hash_password
    from app.auth.service import AuthError, check_password
    from app.db.models import AuthToken

    u = _user(db, args.username)
    try:
        pw = check_password(args.password)
    except AuthError as e:
        raise SystemExit(e.message)
    u.password_hash = hash_password(pw)
    db.execute(delete(AuthToken).where(AuthToken.user_id == u.id))
    db.commit()
    print(f"{u.username} 的密码已重置，原有登录已全部注销")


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


def cmd_create(db, args) -> None:
    from app.auth import invites

    class_id = None
    if args.role == "student":
        if not args.klass:
            raise SystemExit("学生邀请码必须带 --class <class_id 或班级名>（list-classes 查看）")
        class_id = _class(db, args.klass).id
    elif args.klass:
        raise SystemExit("老师邀请码不绑定班级，去掉 --class")
    try:
        inv = invites.create_invite(
            db, args.role, class_id=class_id, max_uses=args.max_uses, expires_in_days=args.expires_days, note=args.note or "",
        )
    except invites.InviteError as e:
        raise SystemExit(e.message)
    role = "老师" if inv.role == "teacher" else "学生"
    exp = f"，{inv.expires_at:%Y-%m-%d %H:%M} UTC 过期" if inv.expires_at else "，不过期"
    print(f"已生成{role}邀请码（可用 {inv.max_uses} 次{exp}）：")
    print(inv.code)


def cmd_list_invites(db, args) -> None:
    from app.auth import invites
    from app.db.models import Class

    class_id = _class(db, args.klass).id if args.klass else None
    rows = invites.list_invites(db, class_id=class_id, include_inactive=args.all)
    classes = {c.id: c.name for c in db.scalars(select(Class))}
    print(f"{'邀请码':<10}{'角色':<8}{'班级':<16}{'已用/上限':<12}{'状态':<8}{'过期（UTC）':<18}备注")
    for i in rows:
        if i.disabled:
            state = "已禁用"
        elif (i.used_count or 0) >= (i.max_uses or 0):
            state = "已用完"
        elif not invites.is_usable(i):
            state = "已过期"
        else:
            state = "可用"
        exp = f"{i.expires_at:%Y-%m-%d %H:%M}" if i.expires_at else "-"
        klass = classes.get(i.class_id, i.class_id) if i.class_id else "-"
        print(f"{i.code:<10}{i.role:<8}{klass:<16}{f'{i.used_count}/{i.max_uses}':<12}{state:<8}{exp:<18}{i.note or ''}")
    print(f"共 {len(rows)} 个邀请码" + ("" if args.all else "（只列能用的，--all 看全部）"))


def cmd_disable_invite(db, args) -> None:
    from app.auth import invites

    inv = invites.get_invite(db, args.code)
    if inv is None:
        raise SystemExit(f"没有邀请码 {args.code}")
    invites.disable_invite(db, inv)
    print(f"邀请码 {inv.code} 已禁用")


def main(argv: list[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(prog="python -m scripts.invite", description="邀请码、账号角色与班级管理")
    ap.add_argument("--db", help="数据库 URL（默认 config/.env 的 DATABASE_URL）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("create", help="生成邀请码（打印码）")
    p.add_argument("--role", choices=ROLES, required=True)
    p.add_argument("--class", dest="klass", help="班级 id 或班级名（学生码必填）")
    p.add_argument("--max-uses", type=int, help="可用次数（默认老师码 1、学生码 300）")
    p.add_argument("--expires-days", type=int, help="几天后过期（默认不过期）")
    p.add_argument("--note", default="", help="备注")
    p.set_defaults(fn=cmd_create)

    p = sub.add_parser("list-invites", help="列出邀请码")
    p.add_argument("--class", dest="klass", help="只看某个班级（id 或班级名）")
    p.add_argument("--all", action="store_true", help="也列出已禁用 / 已用完 / 已过期的")
    p.set_defaults(fn=cmd_list_invites)

    p = sub.add_parser("disable-invite", help="禁用邀请码")
    p.add_argument("code")
    p.set_defaults(fn=cmd_disable_invite)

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

    p = sub.add_parser("set-password", help="重置密码（并注销该账号所有登录）")
    p.add_argument("username")
    p.add_argument("password")
    p.set_defaults(fn=cmd_set_password)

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
