from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime, timedelta
from functools import wraps
import random
import string
import uuid

app = Flask(__name__)
app.secret_key = 'tv-station-secret-key-2026-change-this'

# ========== Firebase ==========
try:
    cred = credentials.Certificate('firebase-creds.json')
    firebase_admin.initialize_app(cred)
    db = firestore.client()
    print("✅ تم الاتصال بـ Firebase بنجاح")
except Exception as e:
    print(f"❌ خطأ في Firebase: {e}")
    db = None

# ========== الأدوار ==========
ROLES = {
    'admin': 'مدير القناة',
    'manager': 'موزع المهام',
    'photographer': 'مصور',
    'editor': 'معد',
    'montage': 'مونتاج',
    'accountant': 'محاسب',
    'broadcast': 'موظف بث'
}

# أنواع التصوير
SHOOT_TYPES = {
    'program': 'برنامج',
    'report': 'تقرير',
    'reel': 'ريلز'
}

# أنواع المايكروفونات
MIC_TYPES = {
    'shotgun': 'شوتقن (Shotgun)',
    'handheld': 'هاند مايك (Handheld)'
}

# ========== تسجيل الدخول ==========
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('الرجاء تسجيل الدخول', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_role' not in session or session['user_role'] not in allowed_roles:
                flash('ليس لديك صلاحية', 'error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# ========== الصفحة الرئيسية ==========
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

# ========== تسجيل الدخول ==========
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        if not db:
            flash('خطأ في الاتصال', 'error')
            return render_template('login.html')
        
        users_ref = db.collection('users')
        query = users_ref.where('username', '==', username).limit(1).stream()
        
        user_doc = None
        for doc in query:
            user_doc = doc
            break
        
        if not user_doc:
            flash('اسم المستخدم أو كلمة المرور غير صحيحة', 'error')
            return render_template('login.html')
        
        user = user_doc.to_dict()
        user_id = user_doc.id
        
        if 'password' not in user or user['password'] != password:
            flash('اسم المستخدم أو كلمة المرور غير صحيحة', 'error')
            return render_template('login.html')
        
        session['user_id'] = user_id
        session['user_name'] = user['name']
        session['user_role'] = user['role']
        session['user_username'] = user.get('username', '')
        
        users_ref.document(user_id).update({'last_login': datetime.now()})
        
        flash(f'أهلاً {user["name"]}!', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('تم تسجيل الخروج', 'success')
    return redirect(url_for('login'))

# ========== لوحة التحكم ==========
@app.route('/dashboard')
@login_required
def dashboard():
    stats = {}
    
    if db:
        # عدد الموظفين
        users = db.collection('users').where('status', '==', 'نشط').stream()
        stats['active_staff'] = sum(1 for _ in users)
        
        # عدد المهام
        missions = db.collection('missions').where('status', '==', 'نشطة').stream()
        stats['active_missions'] = sum(1 for _ in missions)
        
        # عدد المعدات
        equipment = db.collection('equipment').stream()
        stats['total_equipment'] = sum(1 for _ in equipment)
    
    return render_template('dashboard.html', stats=stats)

# ========== إدارة الموظفين ==========
@app.route('/staff')
@login_required
@role_required('admin')
def staff_list():
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('dashboard'))
    
    users = db.collection('users').order_by('name').stream()
    staff_list = [dict(user.to_dict(), id=user.id) for user in users]
    
    return render_template('staff_list.html', staff=staff_list, roles=ROLES)

@app.route('/staff/add', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def add_staff():
    if request.method == 'POST':
        if not db:
            flash('خطأ في الاتصال', 'error')
            return redirect(url_for('staff_list'))
        
        name = request.form.get('name')
        roles_list = request.form.getlist('roles')  # أدوار متعددة
        phone = request.form.get('phone', '')
        salary = request.form.get('salary', '0')
        
        if not roles_list:
            flash('يجب اختيار دور واحد على الأقل', 'error')
            return render_template('add_staff.html', roles=ROLES)
        
        username = name.strip()
        
        existing = db.collection('users').where('username', '==', username).limit(1).stream()
        if any(True for _ in existing):
            flash('هذا الاسم موجود مسبقاً', 'error')
            return render_template('add_staff.html', roles=ROLES)
        
        password = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
        
        # تحديد الدور الرئيسي (أول دور)
        main_role = roles_list[0]
        
        db.collection('users').add({
            'name': name,
            'username': username,
            'password': password,
            'role': main_role,  # الدور الرئيسي
            'roles': roles_list,  # كل الأدوار
            'phone': phone,
            'salary': salary,
            'status': 'نشط',
            'created_at': datetime.now(),
            'created_by': session.get('user_name')
        })
        
        flash(f'تم إضافة {name}', 'success')
        session['new_staff_username'] = username
        session['new_staff_password'] = password
        return redirect(url_for('staff_credentials'))
    
    return render_template('add_staff.html', roles=ROLES)

@app.route('/staff/credentials')
@login_required
@role_required('admin')
def staff_credentials():
    username = session.pop('new_staff_username', None)
    password = session.pop('new_staff_password', None)
    
    if not username or not password:
        return redirect(url_for('staff_list'))
    
    return render_template('staff_credentials.html', username=username, password=password)

@app.route('/staff/edit/<staff_id>', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def edit_staff(staff_id):
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('staff_list'))
    
    staff_ref = db.collection('users').document(staff_id)
    staff_doc = staff_ref.get()
    
    if not staff_doc.exists:
        flash('الموظف غير موجود', 'error')
        return redirect(url_for('staff_list'))
    
    if request.method == 'POST':
        roles_list = request.form.getlist('roles')
        
        if not roles_list:
            flash('يجب اختيار دور واحد على الأقل', 'error')
            staff = staff_doc.to_dict()
            staff['id'] = staff_id
            return render_template('edit_staff.html', staff=staff, roles=ROLES)
        
        updates = {
            'name': request.form.get('name'),
            'role': roles_list[0],  # الدور الرئيسي
            'roles': roles_list,  # كل الأدوار
            'phone': request.form.get('phone', ''),
            'salary': request.form.get('salary', '0'),
            'status': request.form.get('status'),
            'updated_at': datetime.now()
        }
        
        new_password = request.form.get('new_password')
        if new_password:
            updates['password'] = new_password
        
        staff_ref.update(updates)
        flash('تم تحديث البيانات', 'success')
        return redirect(url_for('staff_list'))
    
    staff = staff_doc.to_dict()
    staff['id'] = staff_id
    return render_template('edit_staff.html', staff=staff, roles=ROLES)

@app.route('/staff/delete/<staff_id>', methods=['POST'])
@login_required
@role_required('admin')
def delete_staff(staff_id):
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('staff_list'))
    
    if staff_id == session.get('user_id'):
        flash('لا يمكنك حذف حسابك', 'error')
        return redirect(url_for('staff_list'))
    
    db.collection('users').document(staff_id).delete()
    flash('تم الحذف', 'success')
    return redirect(url_for('staff_list'))

# ========== الحضور والغيابات ==========
@app.route('/attendance')
@login_required
def attendance_list():
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('dashboard'))
    
    today = datetime.now().date().isoformat()
    records = db.collection('attendance').where('date', '==', today).stream()
    attendance = [dict(r.to_dict(), id=r.id) for r in records]
    
    return render_template('attendance_list.html', attendance=attendance, today=today)

@app.route('/attendance/checkin', methods=['POST'])
@login_required
def check_in():
    if not db:
        return jsonify({'success': False, 'message': 'خطأ'}), 500
    
    user_id = session.get('user_id')
    user_name = session.get('user_name')
    today = datetime.now().date().isoformat()
    
    existing = db.collection('attendance').where('user_id', '==', user_id).where('date', '==', today).stream()
    if any(True for _ in existing):
        return jsonify({'success': False, 'message': 'سجلت حضورك'}), 400
    
    db.collection('attendance').add({
        'user_id': user_id,
        'user_name': user_name,
        'date': today,
        'check_in': datetime.now(),
        'check_out': None,
        'status': 'حاضر'
    })
    
    return jsonify({'success': True, 'message': 'تم التسجيل'}), 200

@app.route('/attendance/checkout', methods=['POST'])
@login_required
def check_out():
    if not db:
        return jsonify({'success': False, 'message': 'خطأ'}), 500
    
    user_id = session.get('user_id')
    today = datetime.now().date().isoformat()
    
    records = db.collection('attendance').where('user_id', '==', user_id).where('date', '==', today).stream()
    
    record = None
    for r in records:
        record = r
        break
    
    if not record:
        return jsonify({'success': False, 'message': 'لم تسجل حضورك'}), 400
    
    db.collection('attendance').document(record.id).update({'check_out': datetime.now()})
    
    return jsonify({'success': True, 'message': 'تم الانصراف'}), 200

# ========== المهام ==========
@app.route('/missions')
@login_required
def missions_list():
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('dashboard'))
    
    missions = db.collection('missions').order_by('date', direction=firestore.Query.DESCENDING).limit(100).stream()
    missions_list = [dict(m.to_dict(), id=m.id) for m in missions]
    
    return render_template('missions_list.html', missions=missions_list)

@app.route('/missions/add', methods=['GET', 'POST'])
@login_required
@role_required('admin', 'manager')
def add_mission():
    if request.method == 'POST':
        if not db:
            flash('خطأ في الاتصال', 'error')
            return redirect(url_for('missions_list'))
        
        shoot_type = request.form.get('shoot_type')
        program_name = request.form.get('program_name')
        
        mission_data = {
            'shoot_type': shoot_type,
            'program_name': program_name,
            'date': request.form.get('date'),
            'time': request.form.get('time'),
            'location': request.form.get('location'),
            'guest': request.form.get('guest', ''),
            'photographers': request.form.getlist('photographers'),
            'editors': request.form.getlist('editors'),
            'montage': request.form.getlist('montage'),
            'cameras': request.form.getlist('cameras'),  # متعدد
            'mics': request.form.getlist('mics'),  # متعدد
            'status': 'نشطة',
            'created_by': session.get('user_name'),
            'created_at': datetime.now()
        }
        
        # حفظ آخر تصوير للبرنامج
        db.collection('program_history').document(program_name).set({
            'last_photographers': mission_data['photographers'],
            'last_editors': mission_data['editors'],
            'last_montage': mission_data['montage'],
            'last_cameras': mission_data['cameras'],
            'last_mics': mission_data['mics'],
            'updated_at': datetime.now()
        })
        
        db.collection('missions').add(mission_data)
        
        flash('تم إضافة المهمة', 'success')
        return redirect(url_for('missions_list'))
    
    # جلب الموظفين حسب الدور
    photographers = []
    editors = []
    montage_staff = []
    
    if db:
        users = db.collection('users').where('status', '==', 'نشط').stream()
        for user in users:
            data = user.to_dict()
            user_roles = data.get('roles', [data.get('role')])
            
            if 'photographer' in user_roles:
                photographers.append(data['name'])
            if 'editor' in user_roles:
                editors.append(data['name'])
            if 'montage' in user_roles:
                montage_staff.append(data['name'])
        
        # جلب المعدات
        equipment = db.collection('equipment').stream()
        cameras = []
        mics = []
        
        for e in equipment:
            e_data = e.to_dict()
            e_data['id'] = e.id
            
            if e_data.get('type') == 'كاميرا':
                cameras.append(e_data)
            elif e_data.get('type') in ['ميكروفون', 'مايك']:
                mics.append(e_data)
    
    return render_template('add_mission.html', 
                         photographers=photographers,
                         editors=editors,
                         montage_staff=montage_staff,
                         cameras=cameras,
                         mics=mics,
                         shoot_types=SHOOT_TYPES)

@app.route('/missions/edit/<mission_id>', methods=['GET', 'POST'])
@login_required
@role_required('admin', 'manager')
def edit_mission(mission_id):
    if not db:
        flash('خطأ في الاتصال', 'error')
        return redirect(url_for('missions_list'))
    
    mission_ref = db.collection('missions').document(mission_id)
    mission_doc = mission_ref.get()
    
    if not mission_doc.exists:
        flash('المهمة غير موجودة', 'error')
        return redirect(url_for('missions_list'))
    
    if request.method == 'POST':
        mission_data = {
            'shoot_type': request.form.get('shoot_type'),
            'program_name': request.form.get('program_name'),
            'date': request.form.get('date'),
            'time': request.form.get('time'),
            'location': request.form.get('location'),
            'guest': request.form.get('guest', ''),
            'photographers': request.form.getlist('photographers'),
            'editors': request.form.getlist('editors'),
            'montage': request.form.getlist('montage'),
            'cameras': request.form.getlist('cameras'),
            'mics': request.form.getlist('mics'),
            'status': request.form.get('status'),
            'updated_at': datetime.now(),
            'updated_by': session.get('user_name')
        }
        
        mission_ref.update(mission_data)
        flash('تم تحديث المهمة', 'success')
        return redirect(url_for('missions_list'))
    
    # جلب البيانات للتعديل
    photographers = []
    editors = []
    montage_staff = []
    cameras = []
    mics = []
    
    if db:
        users = db.collection('users').where('status', '==', 'نشط').stream()
        for user in users:
            data = user.to_dict()
            user_roles = data.get('roles', [data.get('role')])
            
            if 'photographer' in user_roles:
                photographers.append(data['name'])
            if 'editor' in user_roles:
                editors.append(data['name'])
            if 'montage' in user_roles:
                montage_staff.append(data['name'])
        
        equipment = db.collection('equipment').stream()
        for e in equipment:
            e_data = e.to_dict()
            e_data['id'] = e.id
            
            if e_data.get('type') == 'كاميرا':
                cameras.append(e_data)
            elif e_data.get('type') in ['ميكروفون', 'مايك']:
                mics.append(e_data)
    
    mission = mission_doc.to_dict()
    mission['id'] = mission_id
    
    # التأكد من أن القوائم موجودة (تجنب None)
    mission['cameras'] = mission.get('cameras') or []
    mission['mics'] = mission.get('mics') or []
    mission['photographers'] = mission.get('photographers') or []
    mission['editors'] = mission.get('editors') or []
    mission['montage'] = mission.get('montage') or []
    
    return render_template('edit_mission.html',
                         mission=mission,
                         photographers=photographers,
                         editors=editors,
                         montage_staff=montage_staff,
                         cameras=cameras,
                         mics=mics,
                         shoot_types=SHOOT_TYPES)

@app.route('/missions/delete/<mission_id>', methods=['POST'])
@login_required
@role_required('admin', 'manager')
def delete_mission(mission_id):
    if not db:
        flash('خطأ', 'error')
        return redirect(url_for('missions_list'))
    
    db.collection('missions').document(mission_id).delete()
    flash('تم الحذف', 'success')
    return redirect(url_for('missions_list'))

# ========== المعدات ==========
@app.route('/equipment')
@login_required
def equipment_list():
    if not db:
        flash('خطأ', 'error')
        return redirect(url_for('dashboard'))
    
    equipment = db.collection('equipment').stream()
    equipment_list = [dict(e.to_dict(), id=e.id) for e in equipment]
    
    return render_template('equipment_list.html', equipment=equipment_list)

@app.route('/equipment/add', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def add_equipment():
    if request.method == 'POST':
        if not db:
            flash('خطأ', 'error')
            return redirect(url_for('equipment_list'))
        
        db.collection('equipment').add({
            'name': request.form.get('name'),
            'type': request.form.get('type'),
            'code': request.form.get('code'),
            'status': 'متاح',
            'created_at': datetime.now()
        })
        
        flash('تم إضافة المعدة', 'success')
        return redirect(url_for('equipment_list'))
    
    return render_template('add_equipment.html')

@app.route('/equipment/delete/<equipment_id>', methods=['POST'])
@login_required
@role_required('admin')
def delete_equipment(equipment_id):
    if not db:
        flash('خطأ', 'error')
        return redirect(url_for('equipment_list'))
    
    db.collection('equipment').document(equipment_id).delete()
    flash('تم الحذف', 'success')
    return redirect(url_for('equipment_list'))

# ========== التقارير ==========
@app.route('/reports')
@login_required
@role_required('admin')
def reports():
    stats = {}
    
    if db:
        # إحصائيات الموظفين
        users = db.collection('users').stream()
        by_role = {}
        for u in users:
            role = u.to_dict().get('role', 'staff')
            by_role[role] = by_role.get(role, 0) + 1
        stats['staff_by_role'] = by_role
        
        # إحصائيات المهام
        missions = db.collection('missions').stream()
        by_status = {}
        for m in missions:
            status = m.to_dict().get('status', 'نشطة')
            by_status[status] = by_status.get(status, 0) + 1
        stats['missions_by_status'] = by_status
        
        # إحصائيات الحضور
        today = datetime.now().date().isoformat()
        attendance = db.collection('attendance').where('date', '==', today).stream()
        present = sum(1 for a in attendance if a.to_dict().get('status') == 'حاضر')
        stats['present_today'] = present
    
    return render_template('reports.html', stats=stats, roles=ROLES)

# ========== API: جلب آخر تصوير للبرنامج ==========
@app.route('/api/program-history/<program_name>')
@login_required
def get_program_history(program_name):
    if not db:
        return jsonify({'success': False}), 500
    
    doc = db.collection('program_history').document(program_name).get()
    
    if doc.exists:
        return jsonify({'success': True, 'data': doc.to_dict()}), 200
    else:
        return jsonify({'success': False, 'message': 'لا يوجد سجل'}), 404

# ========== API: التحقق من توفر الموظف والمعدات ==========
@app.route('/api/check-availability', methods=['POST'])
@login_required
def check_availability():
    if not db:
        return jsonify({'success': False}), 500
    
    data = request.get_json()
    item_name = data.get('item_name')  # اسم الموظف أو المعدة
    item_type = data.get('item_type', 'staff')  # staff أو equipment
    mission_date = data.get('date')
    
    if not mission_date:
        return jsonify({'success': True, 'busy': False}), 200
    
    # البحث عن مهام في نفس التاريخ
    missions = db.collection('missions').where('date', '==', mission_date).where('status', '==', 'نشطة').stream()
    
    for mission in missions:
        m_data = mission.to_dict()
        
        if item_type == 'staff':
            all_staff = m_data.get('photographers', []) + m_data.get('editors', []) + m_data.get('montage', [])
            
            if item_name in all_staff:
                return jsonify({
                    'success': True,
                    'busy': True,
                    'message': f'{m_data.get("program_name")} - {m_data.get("time")}'
                }), 200
        
        elif item_type == 'equipment':
            all_equipment = m_data.get('cameras', []) + m_data.get('mics', [])
            
            if item_name in all_equipment:
                return jsonify({
                    'success': True,
                    'busy': True,
                    'message': f'{m_data.get("program_name")} - {m_data.get("time")}'
                }), 200
    
    return jsonify({'success': True, 'busy': False}), 200

# ========== API: التحقق من كل العناصر دفعة واحدة ==========
@app.route('/api/check-all-availability', methods=['POST'])
@login_required
def check_all_availability():
    if not db:
        return jsonify({'success': False}), 500
    
    data = request.get_json()
    mission_date = data.get('date')
    
    if not mission_date:
        return jsonify({'success': True, 'busy_items': {}}), 200
    
    busy_items = {}
    
    # البحث عن مهام في نفس التاريخ
    missions = db.collection('missions').where('date', '==', mission_date).where('status', '==', 'نشطة').stream()
    
    for mission in missions:
        m_data = mission.to_dict()
        mission_info = f'{m_data.get("program_name")} - {m_data.get("time")}'
        
        # الموظفين
        for person in m_data.get('photographers', []) + m_data.get('editors', []) + m_data.get('montage', []):
            busy_items[person] = mission_info
        
        # المعدات
        for equipment in m_data.get('cameras', []) + m_data.get('mics', []):
            busy_items[equipment] = mission_info
    
    return jsonify({'success': True, 'busy_items': busy_items}), 200

# ========== تشغيل ==========
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
