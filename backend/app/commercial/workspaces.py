"""Commercial project membership; see LICENSE-COMMERCIAL."""
import secrets
from fastapi import HTTPException
from app.database import connect, current_project_id
from app.security import hash_password, sha256
from app.membership import role_for, change


def role(principal, project_id):
    from app.database import project_scope
    with project_scope(project_id), connect() as conn:
        current = role_for(conn, principal.user_id)
    return "owner" if current == "site" else current


def manage(principal):
    if principal.auth_type not in {'session','mobile'} or role(principal,current_project_id()) != 'owner':
        raise HTTPException(403,'Project owner required')


def members(principal):
    manage(principal)
    with connect() as conn:
        rows=conn.execute('''SELECT u.id,u.username,m.role FROM project_memberships m JOIN users u ON u.id=m.user_id
                            WHERE m.project_id=%s AND m.accepted_at IS NOT NULL AND m.revoked_at IS NULL ORDER BY u.username''',(current_project_id(),)).fetchall()
    return [dict(row) for row in rows]


def invite(principal,username,member_role):
    manage(principal)
    if member_role == 'owner' and not principal.is_admin:
        raise HTTPException(403, 'Site administrator required')
    token=secrets.token_urlsafe(32)
    with connect() as conn:
        if conn.execute('SELECT 1 FROM users WHERE username=%s',(username,)).fetchone():
            raise HTTPException(409,'Account exists. Add that username as an existing member instead.')
        row=conn.execute('''INSERT INTO team_invitations(project_id,username,role,token_hash)
            VALUES(%s,%s,%s,%s) RETURNING id,expires_at''',
            (current_project_id(),username,member_role,sha256(token))).fetchone()
        conn.commit()
    return {**dict(row),'token':token}


def accept(token,password):
    with connect() as conn:
        row=conn.execute('''SELECT * FROM team_invitations WHERE token_hash=%s
            AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>now() FOR UPDATE''',(sha256(token),)).fetchone()
        if not row:
            raise HTTPException(410,'Invitation expired or already used')
        if conn.execute('SELECT 1 FROM users WHERE username=%s',(row['username'],)).fetchone():
            raise HTTPException(409,'Account already exists. Ask the project owner to add your existing account.')
        user=conn.execute('INSERT INTO users(username,password_hash,team_only) VALUES(%s,%s,true) RETURNING id',
                          (row['username'],hash_password(password))).fetchone()
        conn.execute("SELECT set_config('engram.project_id',%s,true)",(str(row['project_id']),))
        conn.execute('INSERT INTO project_memberships(project_id,user_id,role,accepted_at) VALUES(%s,%s,%s,now())',
                     (row['project_id'],user['id'],row['role']))
        conn.execute('UPDATE team_invitations SET accepted_at=now() WHERE id=%s',(row['id'],))
        conn.commit()
    return {'username':row['username'],'project_id':str(row['project_id'])}


def set_member(principal,username,member_role):
    manage(principal)
    return change(principal,username,member_role)
