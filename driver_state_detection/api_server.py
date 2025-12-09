# api_server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import uvicorn
import asyncio
import json
from typing import Dict, List
import threading
import time
import cv2
import base64
import numpy as np

app = FastAPI(title="Driver State Detection API")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Store connected clients
active_connections: List[WebSocket] = []
detection_data = {}
latest_frame = None
frame_lock = threading.Lock()

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast_json(self, data: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except:
                pass

    async def broadcast_bytes(self, data: bytes):
        for connection in self.active_connections:
            try:
                await connection.send_bytes(data)
            except:
                pass

manager = ConnectionManager()

@app.get("/")
async def root():
    return HTMLResponse("""
    <html>
        <head>
            <title>Driver State Detection API</title>
        </head>
        <body>
            <h1>Driver State Detection API</h1>
            <p>WebSocket endpoints:</p>
            <ul>
                <li><code>/ws/detection</code> - Real-time detection data</li>
                <li><code>/ws/video</code> - Video stream</li>
            </ul>
            <p>Open <a href="/dashboard">dashboard</a> for web interface.</p>
        </body>
    </html>
    """)

@app.get("/dashboard")
async def dashboard():
    return HTMLResponse("""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Driver State Dashboard</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background: #f5f5f5; }
            .container { max-width: 1200px; margin: 0 auto; }
            .header { text-align: center; margin-bottom: 30px; }
            .dashboard { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
            .panel { background: white; border-radius: 10px; padding: 20px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            .video-panel { grid-column: 1 / -1; }
            .status-panel { height: 300px; overflow-y: auto; }
            .metrics-panel { height: 300px; }
            .alerts-panel { grid-column: 1 / -1; }
            video { width: 100%; border-radius: 5px; }
            .metric { display: flex; justify-content: space-between; margin: 10px 0; padding: 10px; background: #f8f9fa; border-radius: 5px; }
            .metric-value { font-weight: bold; }
            .alert { padding: 15px; margin: 10px 0; border-radius: 5px; color: white; }
            .alert-danger { background: #dc3545; }
            .alert-warning { background: #ffc107; color: #212529; }
            .alert-info { background: #17a2b8; }
            .status-item { padding: 10px; margin: 5px 0; background: #e9ecef; border-radius: 5px; }
            .direction-indicator { display: inline-block; width: 20px; height: 20px; border-radius: 50%; margin-right: 10px; }
            .direction-left { background: #007bff; }
            .direction-center { background: #28a745; }
            .direction-right { background: #007bff; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>🚗 Driver State Detection Dashboard</h1>
                <p>Real-time monitoring of driver attention and behavior</p>
            </div>
            
            <div class="dashboard">
                <div class="panel video-panel">
                    <h2>Live Camera Feed</h2>
                    <video id="videoFeed" autoplay muted></video>
                </div>
                
                <div class="panel status-panel">
                    <h2>Driver Status</h2>
                    <div id="statusDisplay"></div>
                </div>
                
                <div class="panel metrics-panel">
                    <h2>Real-time Metrics</h2>
                    <div id="metricsDisplay"></div>
                </div>
                
                <div class="panel alerts-panel">
                    <h2>Alerts</h2>
                    <div id="alertsDisplay"></div>
                </div>
            </div>
            
            <div style="margin-top: 30px; text-align: center; color: #666;">
                <p>Driver State Detection System | Made with ❤️ for Road Safety</p>
            </div>
        </div>

        <script>
            const videoFeed = document.getElementById('videoFeed');
            const statusDisplay = document.getElementById('statusDisplay');
            const metricsDisplay = document.getElementById('metricsDisplay');
            const alertsDisplay = document.getElementById('alertsDisplay');
            
            let detectionSocket;
            let videoSocket;
            let currentData = {};
            
            function connectWebSockets() {
                // Connect to detection WebSocket
                detectionSocket = new WebSocket(`ws://${window.location.host}/ws/detection`);
                
                detectionSocket.onmessage = (event) => {
                    const data = JSON.parse(event.data);
                    currentData = data;
                    updateDashboard(data);
                };
                
                detectionSocket.onopen = () => {
                    console.log('Detection WebSocket connected');
                };
                
                detectionSocket.onerror = (error) => {
                    console.error('Detection WebSocket error:', error);
                };
                
                // Connect to video WebSocket
                videoSocket = new WebSocket(`ws://${window.location.host}/ws/video`);
                
                videoSocket.onmessage = (event) => {
                    if (event.data instanceof Blob) {
                        const url = URL.createObjectURL(event.data);
                        videoFeed.src = url;
                    }
                };
                
                videoSocket.onopen = () => {
                    console.log('Video WebSocket connected');
                };
            }
            
            function updateDashboard(data) {
                // Update status
                let statusHTML = '';
                statusHTML += `<div class="status-item">
                    <strong>Attention Level:</strong> ${getAttentionLevel(data)}
                </div>`;
                statusHTML += `<div class="status-item">
                    <strong>Head Direction:</strong> 
                    <span class="direction-indicator direction-${data.head_direction || 'center'}"></span>
                    ${(data.head_direction || 'center').toUpperCase()}
                </div>`;
                statusHTML += `<div class="status-item">
                    <strong>Gaze Direction:</strong> 
                    <span class="direction-indicator direction-${data.gaze_direction || 'center'}"></span>
                    ${(data.gaze_direction || 'center').toUpperCase()}
                </div>`;
                statusHTML += `<div class="status-item">
                    <strong>Looking Duration:</strong> ${(data.direction_duration || 0).toFixed(1)}s
                </div>`;
                
                if (data.special_movements) {
                    if (data.special_movements.mirror_check !== 'normal') {
                        statusHTML += `<div class="status-item">
                            <strong>Action:</strong> ${data.special_movements.mirror_check.replace('_', ' ')}
                        </div>`;
                    }
                    if (data.special_movements.shoulder_check !== 'normal') {
                        statusHTML += `<div class="status-item">
                            <strong>Action:</strong> ${data.special_movements.shoulder_check.replace('_', ' ')}
                        </div>`;
                    }
                }
                
                statusDisplay.innerHTML = statusHTML;
                
                // Update metrics
                let metricsHTML = '';
                metricsHTML += `<div class="metric">
                    <span>EAR Score:</span>
                    <span class="metric-value">${(data.ear_score || 0).toFixed(3)}</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>Gaze Score:</span>
                    <span class="metric-value">${(data.gaze_score || 0).toFixed(3)}</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>PERCLOS:</span>
                    <span class="metric-value">${(data.perclos || 0).toFixed(3)}</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>Head Roll:</span>
                    <span class="metric-value">${(data.head_pose?.roll || 0).toFixed(1)}°</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>Head Pitch:</span>
                    <span class="metric-value">${(data.head_pose?.pitch || 0).toFixed(1)}°</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>Head Yaw:</span>
                    <span class="metric-value">${(data.head_pose?.yaw || 0).toFixed(1)}°</span>
                </div>`;
                metricsHTML += `<div class="metric">
                    <span>FPS:</span>
                    <span class="metric-value">${(data.fps || 0).toFixed(0)}</span>
                </div>`;
                
                metricsDisplay.innerHTML = metricsHTML;
                
                // Update alerts
                let alertsHTML = '';
                if (data.alerts) {
                    if (data.alerts.tired) {
                        alertsHTML += `<div class="alert alert-warning">⚠️ Driver is TIRED</div>`;
                    }
                    if (data.alerts.asleep) {
                        alertsHTML += `<div class="alert alert-danger">🚨 Driver is ASLEEP!</div>`;
                    }
                    if (data.alerts.looking_away) {
                        alertsHTML += `<div class="alert alert-warning">⚠️ Driver is LOOKING AWAY</div>`;
                    }
                    if (data.alerts.distracted) {
                        alertsHTML += `<div class="alert alert-warning">⚠️ Driver is DISTRACTED</div>`;
                    }
                    if (data.alerts.extended_left_look) {
                        alertsHTML += `<div class="alert alert-info">⚠️ Extended LEFT look detected</div>`;
                    }
                    if (data.alerts.extended_right_look) {
                        alertsHTML += `<div class="alert alert-info">⚠️ Extended RIGHT look detected</div>`;
                    }
                    
                    if (alertsHTML === '') {
                        alertsHTML = `<div class="alert alert-info">✅ All systems normal</div>`;
                    }
                }
                
                alertsDisplay.innerHTML = alertsHTML;
            }
            
            function getAttentionLevel(data) {
                if (data.alerts?.asleep) return 'CRITICAL';
                if (data.alerts?.tired) return 'WARNING';
                if (data.alerts?.distracted || data.alerts?.looking_away) return 'LOW';
                if (data.alerts?.extended_left_look || data.alerts?.extended_right_look) return 'MODERATE';
                return 'NORMAL';
            }
            
            // Connect on page load
            window.addEventListener('load', connectWebSockets);
        </script>
    </body>
    </html>
    """)

@app.websocket("/ws/detection")
async def websocket_detection(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Send latest detection data
            if detection_data:
                await websocket.send_json(detection_data)
            await asyncio.sleep(0.1)  # Send updates every 100ms
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.websocket("/ws/video")
async def websocket_video(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            with frame_lock:
                if latest_frame is not None:
                    # Convert frame to JPEG
                    _, buffer = cv2.imencode('.jpg', latest_frame)
                    frame_bytes = buffer.tobytes()
                    await websocket.send_bytes(frame_bytes)
            await asyncio.sleep(0.033)  # ~30 FPS
    except WebSocketDisconnect:
        pass

@app.get("/api/detection")
async def get_detection():
    """Get current detection data"""
    return detection_data

@app.get("/api/status")
async def get_status():
    """Get system status"""
    return {
        "status": "running",
        "clients_connected": len(manager.active_connections),
        "last_update": time.time(),
        "detection_data": detection_data
    }

def update_detection_data(data):
    """Update detection data from main script"""
    global detection_data
    detection_data = data

def update_video_frame(frame):
    """Update video frame from main script"""
    global latest_frame
    with frame_lock:
        latest_frame = frame

def start_server(host="0.0.0.0", port=5000):
    """Start the API server"""
    config = uvicorn.Config(app, host=host, port=port, log_level="info")
    server = uvicorn.Server(config)
    server.run()

if __name__ == "__main__":
    start_server()