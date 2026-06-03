import os
import uuid
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///watchparty.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ---------- Models ----------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default='')
    watch_time = db.Column(db.String(50), nullable=True)  # ISO format
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    creator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    creator = db.relationship('User', backref='rooms_created')
    movies = db.relationship('Movie', backref='room', lazy='dynamic', cascade='all, delete-orphan')

class Movie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'), nullable=False)
    title = db.Column(db.String(300), nullable=False)
    genre = db.Column(db.String(50), nullable=False)  # comedy, drama, horror, etc.
    imdb_rating = db.Column(db.Float, nullable=True)
    poster_url = db.Column(db.String(500), nullable=True)
    proposed_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    proposed_by = db.relationship('User', backref='movies_proposed')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    votes = db.relationship('Vote', backref='movie', lazy='dynamic', cascade='all, delete-orphan')
    comments = db.relationship('Comment', backref='movie', lazy='dynamic', cascade='all, delete-orphan')

class Vote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    vote_type = db.Column(db.String(10), nullable=False)  # 'up' or 'down'
    vibe = db.Column(db.String(50), nullable=True)  # genre preference of voter
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('movie_id', 'user_id', name='unique_vote'),)

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='comments')

# ---------- Helpers ----------
def get_current_user():
    username = session.get('username')
    if not username:
        return None
    user = User.query.filter_by(username=username).first()
    if not user:
        user = User(username=username)
        db.session.add(user)
        db.session.commit()
    return user

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def get_vibe_counts(movie):
    """Return dict of vibe -> count for upvotes on this movie."""
    counts = db.session.query(Vote.vibe, func.count(Vote.id)).filter(
        Vote.movie_id == movie.id,
        Vote.vote_type == 'up',
        Vote.vibe.isnot(None)
    ).group_by(Vote.vibe).all()
    return {vibe: cnt for vibe, cnt in counts}

# ---------- Routes ----------
@app.route('/')
def index():
    rooms = Room.query.order_by(Room.created_at.desc()).all()
    return render_template('index.html', rooms=rooms, current_user=get_current_user())

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        if username:
            session['username'] = username
            # ensure user exists
            get_current_user()
            return redirect(url_for('index'))
        flash('Username cannot be empty.', 'error')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('username', None)
    return redirect(url_for('index'))

@app.route('/room/new', methods=['GET', 'POST'])
@login_required
def create_room():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        if not name:
            flash('Room name is required.', 'error')
            return render_template('create_room.html')
        user = get_current_user()
        room = Room(name=name, description=description, creator_id=user.id)
        db.session.add(room)
        db.session.commit()
        return redirect(url_for('room_detail', room_id=room.id))
    return render_template('create_room.html')

@app.route('/room/<int:room_id>')
def room_detail(room_id):
    room = Room.query.get_or_404(room_id)
    movies = room.movies.order_by(Movie.created_at.desc()).all()
    # For each movie, compute vote summary and vibe counts
    movie_data = []
    for movie in movies:
        upvotes = Vote.query.filter_by(movie_id=movie.id, vote_type='up').count()
        downvotes = Vote.query.filter_by(movie_id=movie.id, vote_type='down').count()
        comment_count = Comment.query.filter_by(movie_id=movie.id).count()
        vibe_counts = get_vibe_counts(movie)
        # check if current user voted
        user = get_current_user()
        user_vote = None
        if user:
            vote = Vote.query.filter_by(movie_id=movie.id, user_id=user.id).first()
            if vote:
                user_vote = {'type': vote.vote_type, 'vibe': vote.vibe}
        movie_data.append({
            'movie': movie,
            'upvotes': upvotes,
            'downvotes': downvotes,
            'comment_count': comment_count,
            'vibe_counts': vibe_counts,
            'user_vote': user_vote
        })
    return render_template('room.html', room=room, movie_data=movie_data, current_user=get_current_user())

@app.route('/room/<int:room_id>/movie/add', methods=['POST'])
@login_required
def add_movie(room_id):
    room = Room.query.get_or_404(room_id)
    title = request.form.get('title', '').strip()
    genre = request.form.get('genre', '').strip().lower()
    imdb_rating = request.form.get('imdb_rating', type=float)
    poster_url = request.form.get('poster_url', '').strip()
    if not title or not genre:
        flash('Title and genre are required.', 'error')
        return redirect(url_for('room_detail', room_id=room_id))
    valid_genres = ['comedy', 'drama', 'horror', 'action', 'sci-fi', 'romance', 'thriller', 'documentary', 'animation', 'other']
    if genre not in valid_genres:
        flash('Please select a valid genre.', 'error')
        return redirect(url_for('room_detail', room_id=room_id))
    user = get_current_user()
    movie = Movie(
        room_id=room.id,
        title=title,
        genre=genre,
        imdb_rating=imdb_rating,
        poster_url=poster_url,
        proposed_by_id=user.id
    )
    db.session.add(movie)
    db.session.commit()
    return redirect(url_for('room_detail', room_id=room_id))

@app.route('/movie/<int:movie_id>/vote', methods=['POST'])
@login_required
def vote_movie(movie_id):
    movie = Movie.query.get_or_404(movie_id)
    user = get_current_user()
    vote_type = request.form.get('vote_type')
    vibe = request.form.get('vibe', '').strip().lower() or None
    if vote_type not in ('up', 'down'):
        flash('Invalid vote type.', 'error')
        return redirect(url_for('room_detail', room_id=movie.room_id))
    # Upsert vote
    existing_vote = Vote.query.filter_by(movie_id=movie.id, user_id=user.id).first()
    if existing_vote:
        existing_vote.vote_type = vote_type
        existing_vote.vibe = vibe
    else:
        vote = Vote(movie_id=movie.id, user_id=user.id, vote_type=vote_type, vibe=vibe)
        db.session.add(vote)
    db.session.commit()
    return redirect(url_for('room_detail', room_id=movie.room_id))

@app.route('/movie/<int:movie_id>/comment', methods=['POST'])
@login_required
def add_comment(movie_id):
    movie = Movie.query.get_or_404(movie_id)
    user = get_current_user()
    content = request.form.get('content', '').strip()
    if not content:
        flash('Comment cannot be empty.', 'error')
        return redirect(url_for('room_detail', room_id=movie.room_id))
    comment = Comment(movie_id=movie.id, user_id=user.id, content=content)
    db.session.add(comment)
    db.session.commit()
    return redirect(url_for('room_detail', room_id=movie.room_id))

@app.route('/room/<int:room_id>/set_time', methods=['POST'])
@login_required
def set_watch_time(room_id):
    room = Room.query.get_or_404(room_id)
    watch_time = request.form.get('watch_time', '').strip()
    if watch_time:
        room.watch_time = watch_time
        db.session.commit()
    return redirect(url_for('room_detail', room_id=room_id))

# ---------- Init DB ----------
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)
# adjust
