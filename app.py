from flask import Flask, render_template, request, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config['SECRET_KEY'] = 'pharmacy-secret-key-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///pharmacy_queue.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Database Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    full_name = db.Column(db.String(100))
    email = db.Column(db.String(120))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Token(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token_number = db.Column(db.Integer, unique=True, nullable=False)
    customer_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    service_type = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(20), default='waiting')
    join_time = db.Column(db.DateTime, default=datetime.utcnow)
    serve_time = db.Column(db.DateTime)
    complete_time = db.Column(db.DateTime)
    served_by = db.Column(db.String(80))

def init_db():
    with app.app_context():
        db.create_all()
        
        if not User.query.filter_by(username='admin').first():
            admin = User(
                username='admin',
                password=generate_password_hash('admin123'),
                role='admin',
                full_name='System Administrator',
                email='admin@pharmacy.com'
            )
            db.session.add(admin)
        
        if not User.query.filter_by(username='pharmacist').first():
            pharmacist = User(
                username='pharmacist',
                password=generate_password_hash('pharma123'),
                role='pharmacist',
                full_name='John Pharmacist',
                email='pharmacist@pharmacy.com'
            )
            db.session.add(pharmacist)
        
        db.session.commit()
        print("✅ Database initialized successfully!")

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    user = User.query.filter_by(username=data.get('username')).first()
    
    if user and check_password_hash(user.password, data.get('password')) and user.is_active:
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = user.role
        return jsonify({'success': True, 'role': user.role})
    
    return jsonify({'success': False, 'message': 'Invalid credentials'})

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'success': True})

@app.route('/join_queue', methods=['POST'])
def join_queue():
    data = request.get_json()
    last_token = Token.query.order_by(Token.token_number.desc()).first()
    next_token = (last_token.token_number + 1) if last_token else 1
    
    token = Token(
        token_number=next_token,
        customer_name=data.get('name'),
        phone=data.get('phone'),
        service_type=data.get('service')
    )
    
    db.session.add(token)
    db.session.commit()
    
    return jsonify({'success': True, 'token_id': token.id, 'token_number': token.token_number})

@app.route('/check_status/<int:token_id>')
def check_status(token_id):
    token = Token.query.get(token_id)
    if not token:
        return jsonify({'success': False})
    
    position = Token.query.filter(
        Token.status == 'waiting',
        Token.token_number < token.token_number
    ).count()
    
    waiting_time = (datetime.utcnow() - token.join_time).total_seconds() / 60
    
    return jsonify({
        'success': True,
        'token': {
            'number': token.token_number,
            'name': token.customer_name,
            'service': token.service_type,
            'status': token.status,
            'position': position,
            'waiting_time': round(waiting_time, 1)
        }
    })

@app.route('/get_queue')
def get_queue():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not logged in'})
    
    # Show all non-completed and non-removed tokens for pharmacist
    tokens = Token.query.filter(
        Token.status.in_(['waiting', 'serving'])
    ).order_by(Token.token_number).all()
    
    queue_data = []
    
    for token in tokens:
        waiting_time = (datetime.utcnow() - token.join_time).total_seconds() / 60
        queue_data.append({
            'id': token.id,
            'number': token.token_number,
            'name': token.customer_name,
            'phone': token.phone,
            'service': token.service_type,
            'status': token.status,
            'waiting_time': round(waiting_time, 1)
        })
    
    print(f"DEBUG: Found {len(queue_data)} tokens in queue")  # Debug log
    return jsonify({'success': True, 'queue': queue_data})

@app.route('/serve_token/<int:token_id>', methods=['POST'])
def serve_token(token_id):
    if 'user_id' not in session or session.get('role') != 'pharmacist':
        return jsonify({'success': False, 'message': 'Unauthorized'})
    
    # Set any currently serving token back to waiting
    currently_serving = Token.query.filter_by(status='serving').all()
    for t in currently_serving:
        t.status = 'waiting'
        t.serve_time = None
    
    token = Token.query.get(token_id)
    
    if token:
        token.status = 'serving'
        token.serve_time = datetime.utcnow()
        token.served_by = session.get('username')
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'success': False, 'message': 'Token not found'})

@app.route('/complete_token/<int:token_id>', methods=['POST'])
def complete_token(token_id):
    if 'user_id' not in session or session.get('role') != 'pharmacist':
        return jsonify({'success': False, 'message': 'Unauthorized'})
    
    token = Token.query.get(token_id)
    if token and token.status == 'serving':
        token.status = 'completed'
        token.complete_time = datetime.utcnow()
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'success': False, 'message': 'Token not found or not being served'})

@app.route('/remove_token/<int:token_id>', methods=['POST'])
def remove_token(token_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'})
    
    token = Token.query.get(token_id)
    if token:
        # Admin removes and marks as 'removed', pharmacist can delete
        if session.get('role') == 'admin':
            token.status = 'removed'
            token.complete_time = datetime.utcnow()
            token.served_by = session.get('username') + ' (removed)'
            db.session.commit()
            return jsonify({'success': True, 'action': 'removed'})
        elif session.get('role') == 'pharmacist':
            # Pharmacist can delete from queue
            db.session.delete(token)
            db.session.commit()
            return jsonify({'success': True, 'action': 'deleted'})
        else:
            return jsonify({'success': False, 'message': 'Unauthorized'})
    
    return jsonify({'success': False, 'message': 'Token not found'})

@app.route('/get_all_tokens')
def get_all_tokens():
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'success': False})
    
    tokens = Token.query.order_by(Token.token_number.desc()).all()
    tokens_data = []
    
    for token in tokens:
        waiting_time = None
        if token.join_time:
            if token.complete_time:
                waiting_time = (token.complete_time - token.join_time).total_seconds() / 60
            else:
                waiting_time = (datetime.utcnow() - token.join_time).total_seconds() / 60
        
        tokens_data.append({
            'id': token.id,
            'number': token.token_number,
            'name': token.customer_name,
            'phone': token.phone,
            'service': token.service_type,
            'status': token.status,
            'join_time': token.join_time.strftime('%Y-%m-%d %H:%M:%S'),
            'served_by': token.served_by or '-',
            'waiting_time': round(waiting_time, 1) if waiting_time else '-'
        })
    
    return jsonify({'success': True, 'tokens': tokens_data})

@app.route('/get_pharmacists')
def get_pharmacists():
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'success': False})
    
    pharmacists = User.query.filter_by(role='pharmacist').all()
    pharmacists_data = []
    
    for user in pharmacists:
        pharmacists_data.append({
            'id': user.id,
            'username': user.username,
            'full_name': user.full_name,
            'email': user.email,
            'is_active': user.is_active,
            'created_at': user.created_at.strftime('%Y-%m-%d')
        })
    
    return jsonify({'success': True, 'pharmacists': pharmacists_data})

@app.route('/add_pharmacist', methods=['POST'])
def add_pharmacist():
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'success': False})
    
    data = request.get_json()
    
    if User.query.filter_by(username=data.get('username')).first():
        return jsonify({'success': False, 'message': 'Username already exists'})
    
    new_user = User(
        username=data.get('username'),
        password=generate_password_hash(data.get('password')),
        role='pharmacist',
        full_name=data.get('full_name'),
        email=data.get('email')
    )
    
    db.session.add(new_user)
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/toggle_pharmacist/<int:user_id>', methods=['POST'])
def toggle_pharmacist(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'success': False})
    
    user = User.query.get(user_id)
    if user and user.role == 'pharmacist':
        user.is_active = not user.is_active
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'success': False})

@app.route('/delete_pharmacist/<int:user_id>', methods=['POST'])
def delete_pharmacist(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'success': False})
    
    user = User.query.get(user_id)
    if user and user.role == 'pharmacist':
        db.session.delete(user)
        db.session.commit()
        return jsonify({'success': True})
    
    return jsonify({'success': False})

@app.route('/get_stats')
def get_stats():
    if 'user_id' not in session:
        return jsonify({'success': False})
    
    total = Token.query.count()
    waiting = Token.query.filter_by(status='waiting').count()
    serving = Token.query.filter_by(status='serving').count()
    completed = Token.query.filter_by(status='completed').count()
    removed = Token.query.filter_by(status='removed').count()
    
    return jsonify({
        'success': True,
        'stats': {
            'total': total,
            'waiting': waiting,
            'serving': serving,
            'completed': completed,
            'removed': removed
        }
    })

if __name__ == '__main__':
    init_db()
    print("🚀 Starting Pharmacy Queue Management System...")
    print("📊 Access at: http://localhost:5000")
    print("👤 Admin: admin / admin123")
    print("💊 Pharmacist: pharmacist / pharma123")
    app.run(debug=True, port=5000)
    
    if __name__ == '__main__':
    init_db()
    # For local development
    app.run(debug=True, port=5000)
else:
    # For production (Render, Heroku, etc.)
    init_db()