"""Video routes - now redirects to unified storyboard+video page.
The storyboard page now handles both storyboard editing and video generation.
Legacy merge and status endpoints are kept for backward compatibility."""

import os
import logging
import shutil
import uuid
import subprocess
import tempfile
import requests as http_requests
from flask import render_template, request, jsonify, current_app, send_from_directory, redirect, url_for
from flask_login import login_required, current_user
from app.routes import video_bp
from app.models.project import Project, Storyboard, Video, Character, Background
from app.services.video_gen import get_video_service
from app.utils.decorators import project_owner_required
from app import db

logger = logging.getLogger(__name__)


@video_bp.route('/projects/<int:project_id>/videos')
@login_required
@project_owner_required
def view_videos(project_id):
    """Redirect to the unified storyboard+video page."""
    return redirect(url_for('storyboard.view_storyboard', project_id=project_id))


@video_bp.route('/projects/<int:project_id>/videos/prompt-preview/<int:sb_id>')
@login_required
@project_owner_required
def prompt_preview(project_id, sb_id):
    """Redirect to storyboard prompt preview."""
    return redirect(url_for('storyboard.prompt_preview', project_id=project_id, sb_id=sb_id))


@video_bp.route('/projects/<int:project_id>/videos/generate', methods=['POST'])
@login_required
@project_owner_required
def generate_video(project_id):
    """Redirect to storyboard video generation."""
    data = request.get_json() or {}
    storyboard_id = data.get('storyboard_id')
    if storyboard_id:
        return redirect(url_for('storyboard.generate_video', project_id=project_id, sb_id=storyboard_id), code=307)
    return jsonify({'success': False, 'message': '请使用新的分镜+视频页面。'}), 400


@video_bp.route('/projects/<int:project_id>/videos/generate-chained', methods=['POST'])
@login_required
@project_owner_required
def generate_chained_video(project_id):
    """Redirect to storyboard chained generation."""
    return redirect(url_for('storyboard.generate_chained', project_id=project_id), code=307)


@video_bp.route('/projects/<int:project_id>/videos/<int:video_id>/delete', methods=['POST'])
@login_required
@project_owner_required
def delete_video(project_id, video_id):
    """Redirect to storyboard video delete."""
    return redirect(url_for('storyboard.delete_video', project_id=project_id, video_id=video_id), code=307)


@video_bp.route('/projects/<int:project_id>/videos/<int:video_id>/status')
@login_required
@project_owner_required
def video_status(project_id, video_id):
    """Legacy status check - delegates to video service directly."""
    video = Video.query.filter_by(id=video_id, project_id=project_id).first_or_404()

    try:
        video_service = get_video_service()
        result = video_service.check_status(video.video_url)
        new_status = result.get('status', video.status)
        if new_status == 'completed':
            video.status = 'completed'
            video.video_url = result.get('video_url', video.video_url)
        elif new_status == 'failed':
            video.status = 'failed'
        db.session.commit()
    except Exception:
        pass

    return jsonify({
        'id': video.id,
        'status': video.status,
        'video_url': video.video_url,
    })


@video_bp.route('/projects/<int:project_id>/videos/merge', methods=['POST'])
@login_required
@project_owner_required
def merge_videos(project_id):
    """Redirect to storyboard merge."""
    return redirect(url_for('storyboard.merge_videos', project_id=project_id), code=307)


@video_bp.route('/uploads/merged/<path:filename>')
@login_required
def serve_merged_video(filename):
    merged_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'merged')
    return send_from_directory(merged_dir, filename)


@video_bp.route('/uploads/last_frames/<path:filename>')
@login_required
def serve_last_frame(filename):
    frames_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'last_frames')
    return send_from_directory(frames_dir, filename)
