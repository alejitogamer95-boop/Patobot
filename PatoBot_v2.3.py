# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'patobot.py'
# Bytecode version: 3.10.b1 (3439)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

global CONTADOR_LIKES_GENERAL
global TIEMPO_INICIO
global ULTIMO_SKIP_TIEMPO
# ***<module>: Failure: Compilation Error
import os
import base64
import re
import time
import json
import threading
import queue
import asyncio
import io
import unicodedata
import colorsys
import urllib.request
import urllib.parse
import urllib.error
import webbrowser
from collections import deque, defaultdict
import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, font
from flask import Flask, render_template_string, Response, request
import pygame
from TikTokLive import TikTokLiveClient
from TikTokLive.events import ConnectEvent, CommentEvent, GiftEvent, FollowEvent, LikeEvent, RoomUserSeqEvent
try:
    from TikTokLive.events import EmoteChatEvent
except ImportError:
    EmoteChatEvent = None
import edge_tts
try:
    from gtts import gTTS
except ImportError:
    gTTS = None
import psutil
app = Flask(__name__)
overlay_subscribers = []

# Temporizador de stream (estado compartido entre el panel y el overlay).
TIMER_LOCK = threading.RLock()
TIMER_REMAINING = 600.0
TIMER_DEADLINE = None
TIMER_RUNNING = False
TIMER_SETTINGS = {
    "start_minutes": 10,
    "coin_seconds": 1,
    "gift_seconds": 30,
    "follow_seconds": 10,
    "like_seconds": 0.001,
    "gift_coin_ranges": [{"min_coins": 5, "max_coins": 10, "seconds": 30, "enabled": True}],
    "coin_enabled": True, "follow_enabled": True, "like_enabled": True,
}

def formatear_tiempo_hms(total_seconds):
    """Devuelve segundos como HH:MM:SS, admitiendo horas superiores a 99."""
    try:
        total = max(0, int(round(float(total_seconds))))
    except (TypeError, ValueError):
        total = 0
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def parsear_tiempo_hms(value):
    """Convierte HH:MM:SS a segundos. También acepta minutos numéricos antiguos."""
    raw = str(value or "").strip()
    if ":" in raw:
        parts = raw.split(":")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            raise ValueError("Usa el formato HH:MM:SS")
        hours, minutes, seconds = map(int, parts)
        if minutes > 59 or seconds > 59:
            raise ValueError("Los minutos y segundos deben estar entre 00 y 59")
        total = hours * 3600 + minutes * 60 + seconds
    else:
        # Compatibilidad con el formato anterior guardado como minutos.
        total = int(round(float(raw) * 60))
    if total <= 0:
        raise ValueError("El tiempo debe ser mayor que cero")
    return total


def timer_remaining():
    with TIMER_LOCK:
        if TIMER_RUNNING and TIMER_DEADLINE is not None:
            return max(0.0, TIMER_DEADLINE - time.monotonic())
        return max(0.0, TIMER_REMAINING)

def timer_add(seconds):
    global TIMER_REMAINING, TIMER_DEADLINE
    try:
        amount = float(seconds)
    except (TypeError, ValueError):
        return
    if amount <= 0:
        return
    with TIMER_LOCK:
        current = max(0.0, TIMER_DEADLINE - time.monotonic()) if TIMER_RUNNING and TIMER_DEADLINE is not None else TIMER_REMAINING
        current = max(0.0, current) + amount
        if TIMER_RUNNING:
            TIMER_DEADLINE = time.monotonic() + current
        else:
            TIMER_REMAINING = current

def timer_start():
    global TIMER_REMAINING, TIMER_DEADLINE, TIMER_RUNNING
    with TIMER_LOCK:
        if not TIMER_RUNNING:
            TIMER_DEADLINE = time.monotonic() + max(0.0, TIMER_REMAINING)
            TIMER_RUNNING = True

def timer_pause():
    global TIMER_REMAINING, TIMER_DEADLINE, TIMER_RUNNING
    with TIMER_LOCK:
        if TIMER_RUNNING:
            TIMER_REMAINING = max(0.0, (TIMER_DEADLINE or time.monotonic()) - time.monotonic())
            TIMER_DEADLINE = None
            TIMER_RUNNING = False

def timer_reset(seconds=None):
    global TIMER_REMAINING, TIMER_DEADLINE, TIMER_RUNNING
    with TIMER_LOCK:
        if seconds is None:
            seconds = max(1, float(TIMER_SETTINGS.get("start_minutes", 10))) * 60
        TIMER_REMAINING = max(0.0, float(seconds))
        TIMER_DEADLINE = None
        TIMER_RUNNING = False

HTML_BASE_WIDGET = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <style>
        body { 
            font-family: '{{ font_family }}', 'Segoe UI', sans-serif; 
            background: transparent; 
            color: {{ text_color }}; 
            margin: 0; 
            padding: 10px; 
        }
        
        /* DISEÑO ESTÁNDAR */
        .card-standard { 
            background: {{ bg_color }}; 
            border-radius: 12px; 
            padding: 12px; 
            width: 320px; 
            box-shadow: 0 4px 15px rgba(0,0,0,0.5); 
            border: 1px solid {{ border_color }}; 
        }
        .card-standard .title { 
            font-size: 14px; 
            font-weight: bold; 
            color: {{ accent_color }}; 
            text-transform: uppercase; 
            margin-bottom: 10px; 
            text-align: center; 
        }
        .card-standard .item { display: flex; align-items: center; margin-bottom: 8px; font-size: 14px; font-weight: 600; }
        .card-standard .rank { width: 25px; text-align: center; font-weight: bold; }
        .card-standard .name { flex-grow: 1; padding: 0 8px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .card-standard .score { color: {{ accent_color }}; font-weight: bold; display: flex; align-items: center; gap: 4px; }
        .card-standard .single-box { text-align: center; font-size: 16px; font-weight: bold; padding: 10px; }

        /* DISEÑO ESPECIAL TOP LIKES TRANSPARENTE / CUSTOM */
        .toplikes-container {
            background: transparent;
            width: {{ card_width }}px;
            display: flex;
            flex-direction: column;
            gap: {{ gap_size }}px;
        }
        .toplikes-title {
            font-size: {{ title_font_size }}px;
            font-weight: 900;
            color: {{ accent_color }};
            text-shadow: 0 2px {{ glow_intensity }}px {{ shadow_color }};
            text-align: center;
            text-transform: uppercase;
            letter-spacing: 1px;
            margin-bottom: {{ padding_size }}px;
        }
        .toplikes-card {
            display: flex;
            align-items: center;
            background: {{ card_bg }};
            backdrop-filter: blur({{ card_blur }}px);
            -webkit-backdrop-filter: blur({{ card_blur }}px);
            padding: {{ padding_size }}px 12px;
            border-radius: {{ card_radius }}px;
            gap: {{ gap_size }}px;
            border: {{ card_border_width }}px solid {{ border_color }};
            box-shadow: 0 4px {{ shadow_blur }}px {{ shadow_color }};
        }
        .avatar-box {
            position: relative;
            width: {{ avatar_size }}px;
            height: {{ avatar_size }}px;
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .avatar-img {
            width: calc({{ avatar_size }}px - 8px);
            height: calc({{ avatar_size }}px - 8px);
            border-radius: {{ avatar_radius }}%;
            object-fit: cover;
        }
        .frame {
            position: absolute;
            top: 0;
            left: 0;
            width: {{ avatar_size }}px;
            height: {{ avatar_size }}px;
            border-radius: {{ avatar_radius }}%;
            box-sizing: border-box;
        }
        .frame-gold { border: 3px solid #ffd700; box-shadow: 0 0 {{ glow_intensity }}px #ffd700; }
        .frame-silver { border: 3px solid #c0c0c0; box-shadow: 0 0 {{ glow_intensity }}px #c0c0c0; }
        .frame-bronze { border: 3px solid #cd7f32; box-shadow: 0 0 {{ glow_intensity }}px #cd7f32; }
        .frame-default { border: 2px solid {{ border_color }}; }
        .crown {
            position: absolute;
            top: {{ crown_top }}px;
            font-size: {{ crown_size }}px;
            filter: drop-shadow(0 2px 3px {{ shadow_color }});
            display: {{ crown_display }};
            z-index: 3;
        }
        /* Las coronas emoji se muestran limpias: sin sombra ni filtros en ningún diseño. */
        .crown, .crown *, [id^="crown-"] .crown, [id^="donor-crown-"] .crown {
            filter: none !important;
            -webkit-filter: none !important;
            text-shadow: none !important;
            box-shadow: none !important;
        }
        .user-name {
            font-size: {{ font_size }}px;
            font-weight: bold;
            color: {{ text_color }};
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            text-shadow: 0 1px {{ shadow_blur }}px {{ shadow_color }};
        }
        .user-score {
            font-size: calc({{ font_size }}px - 2px);
            font-weight: 800;
            color: {{ accent_color }};
            text-shadow: 0 1px {{ shadow_blur }}px {{ shadow_color }};
            display: flex;
            align-items: center;
            gap: 4px;
        }
        .heart-icon {
            display: inline-block;
            font-size: {{ heart_size }}px;
            transform-origin: center;
        }
        .heart-icon.tap-beat {
            animation: heartTap .9s ease-in-out;
        }
        /* Top Likes personalizado: corona y corazón sin sombras ni filtros. */
        .toplikes-custom .crown,
        .toplikes-custom .heart-icon,
        .topdonator-custom .crown,
        .topdonator-custom .heart-icon {
            filter: none !important;
            text-shadow: none !important;
            -webkit-filter: none !important;
        }
        @keyframes heartTap {
            0%   { transform: scale(1); }
            45%  { transform: scale(1.38); }
            100% { transform: scale(1); }
        }
        .rank-number {
            min-width: 24px;
            text-align: center;
            font-weight: 900;
            color: {{ rank_color }};
            display: {{ rank_display }};
        }
        .rank-badge {
            display: {{ badge_display }};
            min-width: 24px;
            text-align: center;
        }
        .toplikes-card.top-one {
            background: {{ top1_bg }};
            border-color: #ffd700;
            box-shadow: 0 0 {{ glow_intensity }}px rgba(255,215,0,.35), 0 5px {{ shadow_blur }}px {{ shadow_color }};
        }
        /* Clásico vectorial: sombras duras, geométricas y sin desenfoque.
           Se conserva el aspecto limpio de las tarjetas transparentes. */
        .toplikes-custom .toplikes-card,
        .toplikes-custom .toplikes-card.top-one,
        .topdonator-custom .toplikes-card,
        .topdonator-custom .toplikes-card.top-one {
            box-shadow: none !important;
        }
        .toplikes-custom .toplikes-title,
        .toplikes-custom .user-name,
        .toplikes-custom .user-score,
        .topdonator-custom .toplikes-title,
        .topdonator-custom .user-name,
        .topdonator-custom .user-score {
            text-shadow: 2px 2px 0 {{ shadow_color }}, 3px 3px 0 rgba(0,0,0,.24) !important;
        }
        .toplikes-custom .crown,
        .topdonator-custom .crown { filter:none !important; -webkit-filter:none !important; text-shadow:none !important; box-shadow:none !important; }
        .toplikes-custom .crown,
        .toplikes-custom .frame-gold,
        .toplikes-custom .frame-silver,
        .toplikes-custom .frame-bronze,
        .topdonator-custom .crown,
        .topdonator-custom .frame-gold,
        .topdonator-custom .frame-silver,
        .topdonator-custom .frame-bronze {
            filter: none !important;
            box-shadow: 2px 2px 0 rgba(0,0,0,.28) !important;
        }
        /* Regla final: ninguna corona emoji recibe sombra, ni siquiera en Clásico. */
        .toplikes-custom .crown, .topdonator-custom .crown, .crown {
            filter: none !important; -webkit-filter: none !important;
            text-shadow: none !important; box-shadow: none !important;
        }
        /* Tema Día de Muertos: elementos vectoriales SVG y overlay sin tarjeta ni marco */
        .toplikes-dia-muertos .toplikes-card,
        .toplikes-dia-muertos .toplikes-card.top-one {
            background: transparent !important;
            border: 0 !important;
            box-shadow: none !important;
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
        }
        .toplikes-dia-muertos .avatar-img { width: {{ avatar_size }}px; height: {{ avatar_size }}px; }
        .toplikes-dia-muertos .frame { display: none !important; }
        .toplikes-dia-muertos .rank-number { display: none !important; }
        .toplikes-dia-muertos .rank-badge { display: inline-flex !important; min-width:36px; }
        /* Sin sombras en ningún elemento del tema Día de Muertos. */
        .toplikes-dia-muertos, .toplikes-dia-muertos * { text-shadow:none !important; box-shadow:none !important; filter:none !important; }
        .toplikes-dia-muertos .user-name { color:#FFF0CF !important; font-weight:900; letter-spacing:.25px; }
        .toplikes-dia-muertos .user-score { color:#FFC857 !important; font-weight:900; gap:6px; }
        .toplikes-dia-muertos .svg-rank, .toplikes-dia-muertos .svg-heart, .toplikes-dia-muertos .svg-catrina-crown { display:inline-flex; align-items:center; justify-content:center; line-height:0; }
        .toplikes-dia-muertos .svg-rank svg { width:38px; height:44px; overflow:visible; }
        .toplikes-dia-muertos .svg-heart svg { width:{{ heart_size }}px; height:{{ heart_size }}px; overflow:visible; }
        /* La corona se dimensiona según el avatar, no según el tamaño de emoji. */
        .toplikes-dia-muertos .svg-catrina-crown { position:absolute; top:{{ (avatar_size|int * -0.20)|int }}px; left:50%; transform:translateX(-50%); width:{{ (avatar_size|int * 1.10)|int }}px; height:{{ (avatar_size|int * 0.62)|int }}px; z-index:3; pointer-events:none; }
        .toplikes-dia-muertos .svg-catrina-crown svg { display:block; width:100%; height:100%; overflow:visible; }
        /* Top Donadores: medallones/monedas vectoriales de Día de Muertos. */
        .topdonator-dia-muertos .toplikes-card,
        .topdonator-dia-muertos .toplikes-card.top-one {
            background: transparent !important; border: 0 !important; box-shadow: none !important;
            backdrop-filter: none !important; -webkit-backdrop-filter: none !important;
        }
        .topdonator-dia-muertos, .topdonator-dia-muertos * { text-shadow:none !important; box-shadow:none !important; filter:none !important; }
        .topdonator-dia-muertos .user-name { color:#FFF0CF !important; font-weight:900; letter-spacing:.25px; }
        .topdonator-dia-muertos .user-score { color:#FFC857 !important; font-weight:900; gap:6px; }
        .topdonator-dia-muertos .avatar-img { width:{{ avatar_size }}px; height:{{ avatar_size }}px; }
        .topdonator-dia-muertos .frame { display:none !important; }
        .topdonator-dia-muertos .rank-number { display:none !important; }
        .topdonator-dia-muertos .rank-badge { display:inline-flex !important; min-width:38px; align-items:center; justify-content:center; }
        .topdonator-dia-muertos .svg-donor-medal, .topdonator-dia-muertos .svg-donor-coin { display:inline-flex; align-items:center; justify-content:center; line-height:0; }
        .topdonator-dia-muertos .svg-donor-medal svg { width:42px; height:46px; overflow:visible; }
        .topdonator-dia-muertos .svg-donor-coin svg { width:{{ heart_size }}px; height:{{ heart_size }}px; overflow:visible; }
        /* CatLove para rankings y último seguidor: morado/lavanda, rosa y transparencia. */
        .toplikes-catlove .toplikes-card { background:linear-gradient(145deg,rgba(42,27,69,.91) 0%,rgba(91,64,135,.86) 48%,rgba(135,96,169,.82) 100%) !important; border:1px solid rgba(244,225,255,.9) !important; border-radius:23px !important; box-shadow:0 6px 20px rgba(35,19,59,.28),inset 0 1.5px rgba(255,255,255,.34),inset 0 -1px rgba(218,188,255,.16) !important; backdrop-filter:blur(5px); }
        .toplikes-catlove .user-name { color:#fffaff !important; text-shadow:0 1px 2px rgba(43,25,68,.25) !important; font-weight:900; }
        .toplikes-catlove .user-score { color:#ffc5e2 !important; text-shadow:0 1px 2px rgba(43,25,68,.25) !important; }
        .toplikes-catlove .avatar-img { border-radius:50%; border:2px solid #f0e3ff; box-sizing:border-box; }
        .toplikes-catlove .frame { display:none !important; }
        .toplikes-catlove .rank-number { display:none !important; }
        .toplikes-catlove .rank-badge { display:inline-flex !important; align-items:center; justify-content:center; }
        .toplikes-catlove .catlove-rank svg { width:36px; height:36px; display:block; }
        .toplikes-catlove .catlove-crown { position:absolute; left:50%; top:-5px; transform:translateX(-50%); width:calc({{ avatar_size }}px * .82); height:calc({{ avatar_size }}px * .42); z-index:4; pointer-events:none; }
        .toplikes-catlove .catlove-crown svg { width:100%; height:100%; display:block; overflow:visible; }
        .toplikes-catlove .heart-icon svg, .toplikes-catlove [id^="donor-coin"] svg { width:{{ heart_size }}px; height:{{ heart_size }}px; display:block; }
        .card-catlove { width:320px !important; box-sizing:border-box; padding:14px 16px !important; background:linear-gradient(145deg,rgba(42,27,69,.91),rgba(91,64,135,.86) 48%,rgba(135,96,169,.82)) !important; border:1px solid rgba(244,225,255,.9) !important; border-radius:23px !important; box-shadow:0 6px 20px rgba(35,19,59,.28),inset 0 1.5px rgba(255,255,255,.34) !important; }
        .card-catlove .title { color:#fff0fb !important; text-shadow:none !important; }
        .card-catlove .single-box { color:#fffaff; border-radius:16px; font-weight:900; }
        .toplikes-catlove .catlove-rank svg { filter:drop-shadow(0 2px 2px rgba(43,25,68,.22)); }
        .toplikes-catlove .catlove-crown svg { filter:drop-shadow(0 2px 2px rgba(43,25,68,.24)); }
        .toplikes-catlove .heart-icon svg, .toplikes-catlove [id^="donor-coin"] svg { filter:drop-shadow(0 2px 3px rgba(43,25,68,.22)); }
        .card-catlove .title { letter-spacing:.35px; }
        .card-catlove .single-box { background:linear-gradient(135deg,rgba(255,250,255,.13),rgba(222,198,250,.10)); border:1px solid rgba(241,225,255,.38); }
        /* Paleta alegre exclusiva del Top Likes CatLove: violeta uva, lavanda luminosa y rosa chicle. */
        .toplikes-catlove-likes .user-name { color:#fffaff !important; text-shadow:0 1px 2px rgba(85,48,125,.22) !important; }
        .toplikes-catlove-likes .user-score { color:#ff8fc8 !important; text-shadow:0 1px 2px rgba(85,48,125,.18) !important; }
        .toplikes-catlove-likes .avatar-img { border-color:#e5c8ff !important; }
        .toplikes-catlove-likes .catlove-rank svg { filter:drop-shadow(0 2px 3px rgba(111,70,159,.24)) saturate(1.12); }
        .toplikes-catlove-likes .catlove-crown svg { filter:drop-shadow(0 2px 3px rgba(111,70,159,.24)) saturate(1.08); }
        .toplikes-catlove-likes .heart-icon svg { filter:drop-shadow(0 2px 3px rgba(111,70,159,.2)) saturate(1.12); }
        .toplikes-catlove-likes .toplikes-card { background:transparent !important; border:0 !important; box-shadow:none !important; }
        /* El Top Donadores adopta la paleta alegre del Top Likes, sin tocar el SVG de su moneda. */
        .topdonator-catlove .user-name { color:#fffaff !important; text-shadow:0 1px 2px rgba(85,48,125,.22) !important; }
        .topdonator-catlove .user-score { color:#ff8fc8 !important; text-shadow:0 1px 2px rgba(85,48,125,.18) !important; }
        .topdonator-catlove .avatar-img { border-color:#e5c8ff !important; }
        .topdonator-catlove .catlove-rank svg { filter:drop-shadow(0 2px 3px rgba(111,70,159,.24)) saturate(1.12); }
        .topdonator-catlove .catlove-crown svg { filter:drop-shadow(0 2px 3px rgba(111,70,159,.24)) saturate(1.08); }
        .topdonator-catlove .toplikes-card { background:transparent !important; border:0 !important; box-shadow:none !important; }
        /* La moneda conserva sus propios colores, rellenos, bordes y acabado originales. */
        .topdonator-catlove [id^="donor-coin"] svg { filter:none !important; }
        /* CatLove sin tarjeta: conservar avatares, textos e iconos sobre fondo transparente. */
        .toplikes-catlove .toplikes-card,
        .toplikes-catlove .toplikes-card.top-one,
        .card-catlove {
            background:transparent !important;
            border:0 !important;
            border-radius:0 !important;
            box-shadow:none !important;
            backdrop-filter:none !important;
            -webkit-backdrop-filter:none !important;
        }
        .card-catlove { padding:14px 16px !important; }
        .card-catlove .single-box { background:transparent !important; border:0 !important; box-shadow:none !important; }

        /* NAVIDAD: Top Likes festivo, con verde pino, rojo arándano y detalles dorados. */
        .toplikes-navidad .toplikes-container { gap: {{ gap_size }}px; }
        .toplikes-navidad .toplikes-title {
            color:#ffe7a3 !important; letter-spacing:2px;
            text-shadow:0 0 8px rgba(255,220,130,.45), 2px 2px 0 #174b35 !important;
        }
        .toplikes-navidad .toplikes-title::before { content:"✦  "; color:#e9bd58; }
        .toplikes-navidad .toplikes-title::after { content:"  ✦"; color:#e9bd58; }
        .toplikes-navidad .toplikes-card {
            background:linear-gradient(110deg,rgba(12,65,47,.94),rgba(20,91,62,.88) 58%,rgba(115,31,43,.90)) !important;
            border:1px solid rgba(239,199,105,.88) !important;
            border-radius:15px !important;
            box-shadow:inset 0 1px rgba(255,255,255,.16),0 3px 9px rgba(0,0,0,.22) !important;
            position:relative; overflow:visible;
        }
        .toplikes-navidad .toplikes-card::after {
            content:"❄"; position:absolute; right:9px; top:-9px; color:#eaf8ff;
            font-size:15px; opacity:.9; pointer-events:none;
        }
        /* Navidad sin tarjetas: filas limpias, sin fondo, borde ni sombra. */
        .toplikes-navidad .toplikes-card,
        .toplikes-navidad .toplikes-card.top-one {
            background:transparent !important;
            border:0 !important;
            border-radius:0 !important;
            box-shadow:none !important;
            backdrop-filter:none !important;
            -webkit-backdrop-filter:none !important;
            padding-left:0 !important;
            padding-right:0 !important;
        }
        .toplikes-navidad .toplikes-card::after { display:none !important; }
        /* Paleta navideña unificada: oro cálido, verde pino y rojo bastón. */
        .toplikes-navidad .avatar-img {
            border:2.5px solid #e7c66f !important;
            box-shadow:0 0 0 2px rgba(22,78,55,.92), 0 0 8px rgba(231,198,111,.42) !important;
            box-sizing:border-box;
        }
        .toplikes-navidad .frame { display:none !important; }
        .toplikes-navidad .rank-number { display:none !important; }
        .toplikes-navidad .rank-badge { display:inline-flex !important; min-width:34px; align-items:center; justify-content:center; }
        .toplikes-navidad .user-name {
            color:#fff3d6 !important;
            font-weight:900 !important;
            text-shadow:0 1px 2px #123d2c, 0 0 5px rgba(10,45,31,.55) !important;
        }
        .toplikes-navidad .user-score {
            color:#e9c66d !important;
            font-weight:900 !important;
            text-shadow:0 1px 2px #123d2c !important;
        }
        .toplikes-navidad .heart-icon { filter:none !important; }
        .toplikes-navidad .navidad-rank svg { width:35px; height:38px; display:block; filter:drop-shadow(0 1px 1px rgba(13,54,38,.85)); }
        /* Gorro navideño ajustado al avatar: centrado, proporcionado y sin tapar el rostro. */
        .toplikes-navidad .avatar-box { position:relative; overflow:visible; }
        .toplikes-navidad .navidad-crown {
            position:absolute;
            left:50%;
            top:-19%;
            transform:translateX(-50%) rotate(-7deg);
            width:78%;
            max-width:52px;
            aspect-ratio:60 / 38;
            height:auto;
            z-index:5;
            display:block;
            pointer-events:none;
        }
        .toplikes-navidad .navidad-crown svg { width:100%; height:100%; display:block; overflow:visible; }
        .toplikes-navidad .navidad-heart {
            --foco:#ff334f;
            position:relative;
            isolation:isolate;
            display:inline-flex;
            align-items:center;
            justify-content:center;
            width:{{ heart_size }}px;
            height:{{ heart_size }}px;
            transform-origin:center;
        }
        .toplikes-navidad .navidad-heart::before {
            content:"";
            position:absolute;
            z-index:-1;
            inset:-30%;
            border-radius:50%;
            background:radial-gradient(circle, color-mix(in srgb, var(--foco) 58%, transparent) 0%, color-mix(in srgb, var(--foco) 22%, transparent) 38%, transparent 72%);
            opacity:0;
            transform:scale(.72);
            pointer-events:none;
        }
        .toplikes-navidad .navidad-heart svg { width:100%; height:100%; display:block; overflow:visible; }
        .toplikes-navidad .navidad-heart .bulb-glass {
            fill:var(--foco); opacity:.28; filter:saturate(.65) brightness(.55);
            transition:opacity .12s ease,filter .12s ease;
        }
        .toplikes-navidad .navidad-heart.lights-on .bulb-glass {
            opacity:1; filter:saturate(1.35) brightness(1.3) drop-shadow(0 0 4px var(--foco));
        }
        .toplikes-navidad .navidad-heart.lights-on { transform:scale(1.12); }

        /* Limpieza de sombras: solo se conservan en nombre y taps. */
        .toplikes-navidad,
        .toplikes-navidad *,
        .toplikes-navidad *::before,
        .toplikes-navidad *::after {
            box-shadow:none !important;
            filter:none !important;
            -webkit-filter:none !important;
        }
        .toplikes-navidad .user-name {
            text-shadow:0 1px 2px #123d2c, 0 0 5px rgba(10,45,31,.55) !important;
        }
        .toplikes-navidad .user-score {
            text-shadow:0 1px 2px #123d2c !important;
        }
        .toplikes-navidad .navidad-heart .bulb-glass {
            filter:none !important;
            opacity:.58;
            transform-box:fill-box;
            transform-origin:center;
        }
        .toplikes-navidad .navidad-heart.lights-active {
            animation:navidadLightFloat 2.1s ease-in-out infinite;
        }
        .toplikes-navidad .navidad-heart.lights-active::before {
            animation:navidadHaloTwinkle 2.1s ease-in-out infinite;
        }
        .toplikes-navidad .navidad-heart.lights-active .bulb-glass {
            animation:navidadGlassTwinkle 2.1s ease-in-out infinite;
        }
        /* Brillo de guirnalda: dos destellos cálidos, respiración y pausa. */
        @keyframes navidadLightFloat {
            0%,100% { transform:translateY(0) scale(1); }
            12% { transform:translateY(-1px) scale(1.045); }
            22% { transform:translateY(0) scale(1.005); }
            34% { transform:translateY(-.7px) scale(1.035); }
            46%,76% { transform:translateY(0) scale(1); }
            86% { transform:translateY(-.4px) scale(1.015); }
        }
        @keyframes navidadGlassTwinkle {
            0%,100% { opacity:.58; }
            12% { opacity:1; }
            22% { opacity:.68; }
            34% { opacity:.96; }
            46%,76% { opacity:.58; }
            86% { opacity:.78; }
        }
        @keyframes navidadHaloTwinkle {
            0%,100% { opacity:0; transform:scale(.72); }
            12% { opacity:.9; transform:scale(1.08); }
            22% { opacity:.12; transform:scale(.82); }
            34% { opacity:.72; transform:scale(1); }
            46%,76% { opacity:0; transform:scale(.72); }
            86% { opacity:.28; transform:scale(.9); }
        }

    </style>
</head>
<body>
    {% if design in ["toplikes_custom", "toplikes_dia_muertos", "topdonator_dia_muertos", "toplikes_navidad"] or (design == "catlove" and widget_type in ["topliker", "topdonator"]) %}
    <div class="toplikes-container {{ 'toplikes-navidad' if design == 'toplikes_navidad' and widget_type == 'topliker' else ('toplikes-dia-muertos' if design == 'toplikes_dia_muertos' else ('topdonator-dia-muertos' if design == 'topdonator_dia_muertos' else ('toplikes-custom' if design == 'toplikes_custom' and widget_type == 'topliker' else ('topdonator-custom' if design == 'toplikes_custom' and widget_type == 'topdonator' else (('toplikes-catlove toplikes-catlove-likes' if widget_type == 'topliker' else 'toplikes-catlove topdonator-catlove') if design == 'catlove' else ''))))) }}">
        <div id="content"></div>
    </div>
    {% else %}
    <div class="card-standard {{ 'card-catlove' if design == 'catlove' and widget_type == 'lastfollower' else '' }}">
        <div class="title">{{ title }}</div>
        <div id="content"></div>
    </div>
    {% endif %}

    <script>
        const isPreview = {{ 'true' if preview else 'false' }};
        const evtSource = isPreview ? { onmessage: null } : new EventSource("/stream");
        const widgetType = "{{ widget_type }}";
        const design = "{{ design }}";
        const maxUsers = {{ max_users }};
        let lastLikeEventId = "";
        // Seguimiento local de los puntos del Top Likes.
        // Esto hace que el corazón palpite aunque ULTIMA_ACCION sea
        // reemplazada por otra acción (por ejemplo, una meta general).
        const previousLikeScores = new Map();
        const initializedLikeScores = new Set();

        const navidadLightTimers = new WeakMap();

        function pulseHeart(target, taps) {
            if (!target) return;

            // En Navidad, el foquito late suavemente mientras llegan taps.
            // Cada nuevo evento reinicia el tiempo de inactividad: si dejan
            // de llegar taps, la animación se apaga sin terminar ninguna vuelta.
            if (navidad) {
                const bulb = target.querySelector(".navidad-heart");
                if (!bulb) return;

                const previousTimer = navidadLightTimers.get(target);
                if (previousTimer) clearTimeout(previousTimer);

                bulb.classList.add("lights-active");
                const stopTimer = setTimeout(() => {
                    bulb.classList.remove("lights-active");
                    navidadLightTimers.delete(target);
                }, 420);
                navidadLightTimers.set(target, stopTimer);
                return;
            }

            // Se conserva el comportamiento anterior para los otros diseños.
            const amount = Math.max(1, Math.min(Number(taps) || 1, 20));
            let current = Number(target.dataset.pendingTaps || 0);
            target.dataset.pendingTaps = current + amount;

            if (target.dataset.animating === "true") return;
            target.dataset.animating = "true";

            const beatOne = () => {
                let pending = Number(target.dataset.pendingTaps || 0);
                if (pending <= 0) {
                    target.dataset.animating = "false";
                    return;
                }
                target.dataset.pendingTaps = pending - 1;
                target.classList.remove("tap-beat");
                void target.offsetWidth;
                target.classList.add("tap-beat");
                setTimeout(beatOne, 920);
            };
            beatOne();
        }

        const diaMuertos = design === "toplikes_dia_muertos";
        const navidad = design === "toplikes_navidad";
        const catLove = design === "catlove";
        function svgNavidadRank(rank) {
            // El propio número forma la medalla, con franjas rojas y blancas de bastón de dulce.
            const fontSize = rank >= 10 ? 29 : 36;
            return `<span class="navidad-rank"><svg viewBox="0 0 42 46" role="img" aria-label="puesto ${rank}">
                <defs>
                    <pattern id="candy-stripes-${rank}" patternUnits="userSpaceOnUse" width="9" height="9" patternTransform="rotate(35)">
                        <rect width="9" height="9" fill="#fff8e8"/>
                        <rect width="4.5" height="9" fill="#d9273f"/>
                    </pattern>
                </defs>
                <text x="21" y="34" text-anchor="middle" font-family="Arial Rounded MT Bold, Trebuchet MS, sans-serif"
                    font-size="${fontSize}" font-weight="900" fill="url(#candy-stripes-${rank})"
                    stroke="#e8c66f" stroke-width="5" stroke-linejoin="round" paint-order="stroke fill">${rank}</text>
                <text x="21" y="34" text-anchor="middle" font-family="Arial Rounded MT Bold, Trebuchet MS, sans-serif"
                    font-size="${fontSize}" font-weight="900" fill="url(#candy-stripes-${rank})"
                    stroke="#176044" stroke-width="1.2" stroke-linejoin="round">${rank}</text>
            </svg></span>`;
        }
        function svgNavidadCrown() {
            return `<span class="navidad-crown"><svg viewBox="0 0 60 38" role="img" aria-label="gorro navideño"><path d="M7 29 Q13 8 43 4 Q39 18 51 29Z" fill="#bd3343" stroke="#7c202c" stroke-width="1.6"/><path d="M8 27 Q27 21 51 28 L51 33 Q27 27 7 33Z" fill="#fff4dc" stroke="#d9c7a5" stroke-width="1.2"/><circle cx="44" cy="5" r="5" fill="#fff7e8" stroke="#d8c7aa" stroke-width="1"/></svg></span>`;
        }
        function svgNavidadHeart() {
            // Un foquito individual para cada usuario.
            return `<span class="navidad-heart" aria-label="foquito navideño">
                <svg viewBox="0 0 36 42" role="img" aria-hidden="true">
                    <path d="M13 3 C5 5 2 12 4 19 C5 24 10 27 11 31 H25 C26 27 31 24 32 19 C34 11 28 3 20 2Z" class="bulb-glass" stroke="#f8e9c2" stroke-width="1.8"/>
                    <path d="M12 31 H24 M13 34 H23 M15 37 H21" fill="none" stroke="#d9c99a" stroke-width="2.4" stroke-linecap="round"/>
                    <path d="M11 10 Q8 14 10 18" fill="none" stroke="#fff" stroke-opacity=".8" stroke-width="2" stroke-linecap="round"/>
                </svg>
            </span>`;
        }
        function navidadColorForUser(name) {
            const colors = ["#ff334f", "#31d879", "#43bfff", "#ffd447", "#ff69c8", "#a77bff", "#ff8c36", "#55e5df"];
            const value = String(name || "");
            let hash = 0;
            for (let i = 0; i < value.length; i++) hash = ((hash << 5) - hash + value.charCodeAt(i)) | 0;
            return colors[Math.abs(hash) % colors.length];
        }

        function svgCatPawRank(rank) {
            // Huella de gato con cuatro dedos ovalados y una almohadilla grande, como la referencia.
            return `<span class="catlove-rank"><svg viewBox="0 0 50 50" aria-hidden="true">
                <defs>
                    <linearGradient id="pawFill-${rank}" x1="0" y1="0" x2="0.85" y2="1">
                        <stop offset="0" stop-color="#fff8ff"/>
                        <stop offset="1" stop-color="#b99be8"/>
                    </linearGradient>
                </defs>
                <g fill="url(#pawFill-${rank})" stroke="#7654a8" stroke-width="1.35" stroke-linejoin="round">
                    <ellipse cx="9.5" cy="16" rx="5.1" ry="7" transform="rotate(-24 9.5 16)"/>
                    <ellipse cx="20" cy="9.2" rx="4.9" ry="7.1" transform="rotate(-8 20 9.2)"/>
                    <ellipse cx="30" cy="9.2" rx="4.9" ry="7.1" transform="rotate(8 30 9.2)"/>
                    <ellipse cx="40.5" cy="16" rx="5.1" ry="7" transform="rotate(24 40.5 16)"/>
                    <path d="M25 20.5 C20.7 17.1 14.8 19.1 12.7 24.3 C10.7 29.2 13 35.1 17.5 38.1 C20.2 39.9 22.8 39.4 25 42.2 C27.2 39.4 29.8 39.9 32.5 38.1 C37 35.1 39.3 29.2 37.3 24.3 C35.2 19.1 29.3 17.1 25 20.5 Z"/>
                </g>
                <text x="25" y="33.5" text-anchor="middle" font-size="10.5" font-weight="900" fill="#38234f" stroke="#fbf6ff" stroke-width=".45" paint-order="stroke">${rank}</text>
            </svg></span>`;
        }

        function svgCatLoveCrown() {
            // Corona CatLove: silueta geométrica de tres picos rectos y corazón rosa pequeño.
            return `<span class="catlove-crown"><svg viewBox="0 0 120 58" role="img" aria-label="Corona CatLove de tres picos rectos con corazón rosa">
                <defs>
                    <linearGradient id="catloveCrownFill" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stop-color="#fbf5ff"/>
                        <stop offset="52%" stop-color="#d7c1f4"/>
                        <stop offset="100%" stop-color="#9a75cb"/>
                    </linearGradient>
                    <linearGradient id="catloveCrownBase" x1="0" y1="0" x2="1" y2="0">
                        <stop offset="0%" stop-color="#9872c8"/>
                        <stop offset="50%" stop-color="#f4b9dc"/>
                        <stop offset="100%" stop-color="#8060b4"/>
                    </linearGradient>
                </defs>
                <path d="M12 43 L12 16 L36 31 L60 6 L84 31 L108 16 L108 43 Z" fill="url(#catloveCrownFill)" stroke="#805bb7" stroke-width="2.8" stroke-linejoin="miter"/>
                <path d="M12 43 H108" fill="none" stroke="url(#catloveCrownBase)" stroke-width="5" stroke-linecap="square"/>
                <path d="M60 20 C57.4 16.8 52.7 18.1 53.2 22 C53.6 25.2 60 29.3 60 29.3 C60 29.3 66.4 25.2 66.8 22 C67.3 18.1 62.6 16.8 60 20 Z" fill="#ff9bc8" stroke="#d96da8" stroke-width="1.15" stroke-linejoin="round"/>
                <path d="M55.7 20.7 Q57.6 18.8 59 21" fill="none" stroke="#fff4fb" stroke-width="1.1" stroke-linecap="round"/>
            </svg></span>`;
        }
        function svgCatHeart() {
            // Corazón CatLove con silueta de gatito, carita y detalles rosa/lavanda.
            return `<svg viewBox="0 0 44 42" aria-hidden="true">
                <defs>
                    <linearGradient id="catHeartFill" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stop-color="#fffaff"/>
                        <stop offset="100%" stop-color="#e6d9fb"/>
                    </linearGradient>
                </defs>
                <path d="M22 38 C17 34 4 25 4 15 C4 8 8 4 14 4 L19 11 L22 8 L25 11 L30 4 C36 4 40 8 40 15 C40 25 27 34 22 38Z"
                    fill="url(#catHeartFill)" stroke="#9875c3" stroke-width="1.8" stroke-linejoin="round"/>
                <path d="M10 9 L14 5 L17 12Z M34 9 L30 5 L27 12Z" fill="#f5a4ce" stroke="#d27eae" stroke-width=".8" stroke-linejoin="round"/>
                <ellipse cx="16.5" cy="19" rx="1.7" ry="2.4" fill="#573b70"/>
                <ellipse cx="27.5" cy="19" rx="1.7" ry="2.4" fill="#573b70"/>
                <path d="M20 23 Q22 21 24 23 Q22 26 20 23Z" fill="#f18fbd"/>
                <path d="M22 25 Q19 29 16.5 26 M22 25 Q25 29 27.5 26" fill="none" stroke="#8765b4" stroke-width="1.1" stroke-linecap="round"/>
                <path d="M13 23 L7 22 M13 26 L7 27 M31 23 L37 22 M31 26 L37 27" fill="none" stroke="#a98acb" stroke-width="1" stroke-linecap="round"/>
                <path d="M18 13 Q22 10 26 13" fill="none" stroke="#fff" stroke-width="1.1" stroke-linecap="round" opacity=".9"/>
            </svg>`;
        }
        function svgCatCoin() {
            return `<svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="17" fill="#fff5ff" stroke="#b78bdd" stroke-width="2"/><circle cx="20" cy="20" r="13.5" fill="none" stroke="#e7cfff" stroke-width="1.4"/><path d="M10 17 10 9 17 13Q20 12 23 13L30 9 30 17Q33 24 27 29Q20 34 13 29Q7 24 10 17Z" fill="#c9a4ef" stroke="#8057a8" stroke-width="1.2"/><path d="m12 12 4 3-4 1m16-4-4 3 4 1" fill="#ffb5d4"/><circle cx="16" cy="21" r="1.4" fill="#402957"/><circle cx="24" cy="21" r="1.4" fill="#402957"/><path d="m18 25 2 1 2-1" fill="none" stroke="#ff8fbd" stroke-width="1.4" stroke-linecap="round"/></svg>`;
        }
        function svgHeartPumpkin() {
            return `<span class="svg-heart" aria-label="calabaza-corazón"><svg viewBox="0 0 40 36" role="img">
                <path d="M20 8 C14 -1 2 3 3 14 C4 24 15 31 20 34 C25 31 36 24 37 14 C38 3 26 -1 20 8Z" fill="#f47b20" stroke="#54251a" stroke-width="1.8"/>
                <path d="M20 8 C16 14 16 25 20 34 M11 5 C7 15 12 25 17 31 M29 5 C33 15 28 25 23 31" fill="none" stroke="#ffb347" stroke-width="1.8" stroke-linecap="round"/>
                <path d="M19 7 Q17 1 22 1 Q25 2 23 7" fill="#477a36" stroke="#254c29" stroke-width="1.5"/>
            </svg></span>`;
        }
        function svgTombstone(rank) {
            const palettes = [
                {stone:"#34233f", edge:"#f5c65d", inset:"#75422f", number:"#fff0bd", flower:"#e94b65"},
                {stone:"#292e45", edge:"#d8e5e8", inset:"#64758a", number:"#fff7e8", flower:"#72d6c5"},
                {stone:"#452b32", edge:"#e8a16a", inset:"#9b4f42", number:"#fff0cf", flower:"#f4c34e"},
                {stone:"#30283e", edge:"#c7a6e8", inset:"#655078", number:"#fff0cf", flower:"#e779a7"}
            ];
            const c = palettes[Math.min(rank - 1, 3)];
            const size = rank > 9 ? 10 : 13;
            return `<span class="svg-rank" aria-label="lápida, puesto ${rank}"><svg viewBox="0 0 42 50" role="img">
                <defs><linearGradient id="stone-${rank}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${c.stone}"/><stop offset="1" stop-color="#171923"/></linearGradient></defs>
                <!-- Silueta de lápida con base escalonada y contorno ornamental -->
                <path d="M4 46 V18 Q4 5 14 4 H28 Q38 5 38 18 V46 L34 48 H8 Z" fill="url(#stone-${rank})" stroke="${c.edge}" stroke-width="1.8" stroke-linejoin="round"/>
                <path d="M8 43 V18 Q8 9 15 8 H27 Q34 9 34 18 V43 Z" fill="none" stroke="${c.inset}" stroke-width="1.2"/>
                <path d="M11 17 Q21 11 31 17 M11 37 Q21 41 31 37" fill="none" stroke="${c.edge}" stroke-width=".9" opacity=".9"/>
                <!-- Grabado floral superior y pequeños detalles de papel picado -->
                <g transform="translate(21 17)">
                    <path d="M-7 0 Q-4 -4 0 -2 Q4 -4 7 0 Q4 4 0 2 Q-4 4 -7 0Z" fill="${c.flower}" stroke="${c.edge}" stroke-width=".6"/>
                    <circle r="1.7" fill="#ffe8a1"/>
                    <circle cx="-10" cy="-1" r="1" fill="${c.edge}"/><circle cx="10" cy="-1" r="1" fill="${c.edge}"/>
                </g>
                <path d="M14 24 l2 -2 M27 24 l2 -2" stroke="${c.edge}" stroke-width=".8" stroke-linecap="round"/>
                <text x="21" y="34" text-anchor="middle" font-family="Georgia,serif" font-size="${size}" font-weight="900" fill="${c.number}" stroke="#171923" stroke-width=".35" paint-order="stroke">${rank}</text>
                <path d="M15 39 Q21 36 27 39" fill="none" stroke="${c.edge}" stroke-width="1" stroke-linecap="round"/>
                <circle cx="11" cy="30" r=".8" fill="${c.edge}"/><circle cx="31" cy="30" r=".8" fill="${c.edge}"/>
            </svg></span>`;
        }
        function svgCatrinaCrown() {
            // Corona floral tipo Catrina: vectorial, sin filtros ni sombras y escalada por CSS al avatar.
            const flowers = [
                {x:8,y:43,r:7,p:"#f05a4f",q:"#ffb05a"},
                {x:20,y:30,r:8,p:"#f6c945",q:"#fff0a8"},
                {x:34,y:20,r:9,p:"#e84a78",q:"#ffb4ca"},
                {x:48,y:15,r:8,p:"#fff0d4",q:"#f6c945"},
                {x:63,y:15,r:9,p:"#e84a78",q:"#ffd1df"},
                {x:78,y:21,r:8,p:"#f6c945",q:"#fff0a8"},
                {x:93,y:31,r:8,p:"#f05a4f",q:"#ffb05a"},
                {x:108,y:43,r:7,p:"#fff0d4",q:"#e84a78"}
            ];
            const petals = flowers.map(f => `<g transform="translate(${f.x} ${f.y})">
                <ellipse cy="-${f.r*.52}" rx="${f.r*.37}" ry="${f.r*.58}" fill="${f.p}" stroke="#6b263f" stroke-width=".65"/>
                <ellipse cy="${f.r*.52}" rx="${f.r*.37}" ry="${f.r*.58}" fill="${f.p}" stroke="#6b263f" stroke-width=".65"/>
                <ellipse cx="-${f.r*.52}" rx="${f.r*.58}" ry="${f.r*.37}" fill="${f.p}" stroke="#6b263f" stroke-width=".65"/>
                <ellipse cx="${f.r*.52}" rx="${f.r*.58}" ry="${f.r*.37}" fill="${f.p}" stroke="#6b263f" stroke-width=".65"/>
                <circle r="${f.r*.32}" fill="${f.q}" stroke="#6b263f" stroke-width=".55"/>
                <circle r="${f.r*.12}" fill="#6b263f"/>
            </g>`).join("");
            return `<div class="svg-catrina-crown" aria-label="corona floral detallada de Catrina"><svg viewBox="0 0 116 58" role="img" xmlns="http://www.w3.org/2000/svg">
                <defs><linearGradient id="crown-leaf-gradient" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7fb65a"/><stop offset="1" stop-color="#285b3a"/></linearGradient></defs>
                <!-- Guirnalda curva con hojas alternadas -->
                <path d="M3 48 Q58 -8 113 48" fill="none" stroke="#4a2c32" stroke-width="5.2" stroke-linecap="round"/>
                <path d="M3 47 Q58 -7 113 47" fill="none" stroke="#d6a64b" stroke-width="1.25" stroke-linecap="round"/>
                ${Array.from({length:11},(_,i)=>{const x=8+i*10; const y=44-Math.sin((i/10)*Math.PI)*28; const flip=i%2?1:-1; return `<g transform="translate(${x} ${y}) rotate(${flip*(20+i*2)})"><path d="M0 0 Q-7 -8 -2 -12 Q5 -8 0 0Z" fill="url(#crown-leaf-gradient)" stroke="#244a32" stroke-width=".65"/><path d="M-1 -2 L-2 -9" stroke="#d8d88b" stroke-width=".55"/></g>`;}).join("")}
                <!-- Pequeños capullos y puntos dorados entre las flores -->
                <g fill="#f6c945" stroke="#6b263f" stroke-width=".65"><circle cx="13" cy="34" r="2.2"/><circle cx="27" cy="24" r="2"/><circle cx="42" cy="17" r="2"/><circle cx="72" cy="17" r="2"/><circle cx="87" cy="24" r="2"/><circle cx="102" cy="34" r="2.2"/></g>
                ${petals}
                <!-- Centro ornamental inspirado en la calavera de azúcar -->
                <g transform="translate(58 36)"><path d="M-5 -4 Q0 -9 5 -4 L4 2 L2 5 H-2 L-4 2Z" fill="#fff0d4" stroke="#6b263f" stroke-width=".8"/><circle cx="-2" cy="-1" r="1.15" fill="#e84a78"/><circle cx="2" cy="-1" r="1.15" fill="#e84a78"/><path d="M-1 2 H1 M0 2 V4" stroke="#6b263f" stroke-width=".65" stroke-linecap="round"/></g>
            </svg></div>`;
        }

        const donorDiaMuertos = design === "topdonator_dia_muertos";
        function svgDonorCoin() {
            return `<span class="svg-donor-coin" aria-label="moneda ornamental"><svg viewBox="0 0 40 40" role="img" xmlns="http://www.w3.org/2000/svg">
                <defs><linearGradient id="donor-coin-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff0a6"/><stop offset=".48" stop-color="#e8a72d"/><stop offset="1" stop-color="#9c581b"/></linearGradient></defs>
                <circle cx="20" cy="20" r="18" fill="url(#donor-coin-g)" stroke="#6b3b1b" stroke-width="1.7"/>
                <circle cx="20" cy="20" r="14.5" fill="none" stroke="#fff0b5" stroke-width="1.2" stroke-dasharray="1.5 2"/>
                <path d="M20 9 C16 13 15 17 20 21 C25 17 24 13 20 9Z" fill="#f8e9bf" stroke="#6b3b1b" stroke-width=".8"/><path d="M20 21 V29 M16 25 L20 28 L24 25" fill="none" stroke="#6b3b1b" stroke-width="1.3" stroke-linecap="round"/>
                <circle cx="11" cy="20" r="1.2" fill="#fff0b5"/><circle cx="29" cy="20" r="1.2" fill="#fff0b5"/>
            </svg></span>`;
        }
        function svgDonorMedal(rank) {
            const palette = rank === 1 ? {a:"#fff0a6",b:"#c98520",edge:"#fff0b5",num:"#5c351b"} : rank === 2 ? {a:"#f8fbff",b:"#8799ad",edge:"#e8f2ff",num:"#27384c"} : rank === 3 ? {a:"#ffc28a",b:"#9b4d28",edge:"#ffdfb5",num:"#4c241a"} : {a:"#e5c9f4",b:"#72528c",edge:"#f5e4ff",num:"#fff4d7"};
            return `<span class="svg-donor-medal" aria-label="medallón puesto ${rank}"><svg viewBox="0 0 44 48" role="img" xmlns="http://www.w3.org/2000/svg">
                <defs><linearGradient id="medal-${rank}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${palette.a}"/><stop offset="1" stop-color="${palette.b}"/></linearGradient></defs>
                <path d="M11 2 H20 L22 14 L16 18 L10 14Z" fill="#9d354b" stroke="#f6d27a" stroke-width=".7"/><path d="M24 2 H33 L34 14 L28 18 L22 14Z" fill="#356b64" stroke="#f6d27a" stroke-width=".7"/>
                <circle cx="22" cy="28" r="17" fill="url(#medal-${rank})" stroke="${palette.edge}" stroke-width="1.8"/><circle cx="22" cy="28" r="13.5" fill="none" stroke="${palette.edge}" stroke-width="1" stroke-dasharray="1.5 1.8"/>
                <path d="M22 17 l2.1 4.4 4.8 .7 -3.5 3.4 .8 4.8 -4.2 -2.3 -4.2 2.3 .8 -4.8 -3.5 -3.4 4.8 -.7Z" fill="${palette.edge}" opacity=".9"/>
                <text x="22" y="34" text-anchor="middle" font-family="Georgia,serif" font-size="13" font-weight="900" fill="${palette.num}">${rank}</text>
            </svg></span>`;
        }

        evtSource.onmessage = function(e) {
            const data = isPreview ? {
                topdonators: [
                    {name:"CatrinaDorada", score:12840, avatar:"https://i.pravatar.cc/96?img=47"},
                    {name:"LunaDeCempasuchil", score:8750, avatar:"https://i.pravatar.cc/96?img=44"},
                    {name:"CalaveraAzul", score:6240, avatar:"https://i.pravatar.cc/96?img=12"},
                    {name:"FlorNocturna", score:3180, avatar:"https://i.pravatar.cc/96?img=32"},
                    {name:"Alebrije", score:1460, avatar:"https://i.pravatar.cc/96?img=5"}
                ],
                toplikers: [
                    {name:"FlorDeLuna", score:9820, avatar:"https://i.pravatar.cc/96?img=47"},
                    {name:"PatoReal", score:7640, avatar:"https://i.pravatar.cc/96?img=12"},
                    {name:"Cempasuchil", score:5210, avatar:"https://i.pravatar.cc/96?img=44"}
                ],
                last_follower:"NuevoSeguidor", follows_total:68, total_likes:8450,
                last_action:{id:"preview-demo",type:"gift",name:"CatrinaDorada",avatar:"https://i.pravatar.cc/96?img=47",gift_name:"Rosa",count:3,expires_at:Date.now()/1000+5}
            } : JSON.parse(e.data);
            const content = document.getElementById("content");

            if (widgetType === "topliker") {
                const items = (data.toplikers || []).slice(0, maxUsers);

                if (design === "toplikes_custom" || design === "toplikes_dia_muertos" || navidad || catLove) {
                    if (content.children.length !== items.length) {
                        content.innerHTML = "";
                        items.forEach((item, index) => {
                            content.innerHTML += `
                            <div class="toplikes-card" id="user-card-${index}">
                                <span class="rank-number" id="rank-num-${index}"></span>
                                <span class="rank-badge" id="rank-badge-${index}"></span>
                                <div class="avatar-box">
                                    <div id="crown-${index}"></div>
                                    <img class="avatar-img" id="avatar-${index}" src="">
                                    <div class="frame" id="frame-${index}"></div>
                                </div>
                                <div class="user-info">
                                    <span class="user-name" id="name-${index}"></span>
                                    <span class="user-score"><span class="heart-icon" id="heart-${index}" data-user="">${diaMuertos ? svgHeartPumpkin() : (navidad ? svgNavidadHeart() : (catLove ? svgCatHeart() : "❤️"))}</span> <span id="score-${index}"></span></span>
                                </div>
                            </div>`;
                        });
                    }

                    items.forEach((item, index) => {
                        const itemName = String(item.name || "");
                        const newScore = Number(item.score || 0);
                        const previousScore = previousLikeScores.get(itemName);
                        const heart = document.getElementById(`heart-${index}`);
                        document.getElementById(`rank-num-${index}`).innerText = index + 1;
                        document.getElementById(`rank-badge-${index}`).innerHTML = diaMuertos ? svgTombstone(index + 1) : (navidad ? svgNavidadRank(index + 1) : (catLove ? svgCatPawRank(index + 1) : (index === 0 ? '🥇' : index === 1 ? '🥈' : index === 2 ? '🥉' : '⭐')));
                        document.getElementById(`user-card-${index}`).className = `toplikes-card ${index === 0 ? 'top-one' : ''}`;
                        const frameClass = index === 0 ? "frame-gold" : index === 1 ? "frame-silver" : index === 2 ? "frame-bronze" : "frame-default";
                        document.getElementById(`frame-${index}`).className = `frame ${frameClass}`;
                        document.getElementById(`crown-${index}`).innerHTML = index === 0 ? (diaMuertos ? svgCatrinaCrown() : (navidad ? svgNavidadCrown() : (catLove ? svgCatLoveCrown() : `<div class="crown">👑</div>`))) : "";
                        const avatarEl = document.getElementById(`avatar-${index}`);
                        avatarEl.onerror = () => {
                            avatarEl.onerror = null;
                            avatarEl.src = 'https://www.tiktok.com/favicon.ico';
                        };
                        avatarEl.src = item.avatar || 'https://www.tiktok.com/favicon.ico';
                        document.getElementById(`name-${index}`).innerText = item.name;
                        document.getElementById(`score-${index}`).innerText = item.score;
                        heart.dataset.user = itemName;
                        heart.dataset.score = String(newScore);
                        if (navidad) {
                            const bulb = heart.querySelector(".navidad-heart");
                            if (bulb) bulb.style.setProperty("--foco", navidadColorForUser(itemName));
                        }
                        if (initializedLikeScores.has(itemName) && previousScore !== undefined && newScore > previousScore) {
                            pulseHeart(heart, newScore - previousScore);
                        }
                        previousLikeScores.set(itemName, newScore);
                        initializedLikeScores.add(itemName);
                    });

                } else {
                    if (content.children.length !== items.length) {
                        content.innerHTML = "";
                        items.forEach((item, index) => {
                            content.innerHTML += `<div class="item" id="std-card-${index}">
                                <span class="rank" id="std-rank-${index}"></span>
                                <span class="name" id="std-name-${index}"></span>
                                <span class="score"><span class="heart-icon" id="std-heart-${index}" data-user="">❤️</span> <span id="std-score-${index}"></span></span>
                            </div>`;
                        });
                    }
                    items.forEach((item, index) => {
                        const itemName = String(item.name || "");
                        const newScore = Number(item.score || 0);
                        const previousScore = previousLikeScores.get(itemName);
                        const heart = document.getElementById(`std-heart-${index}`);
                        let badge = (index === 0) ? '🥇' : (index === 1) ? '🥈' : (index === 2) ? '🥉' : (index + 1) + '.';
                        document.getElementById(`std-rank-${index}`).innerText = badge;
                        document.getElementById(`std-name-${index}`).innerText = item.name;
                        document.getElementById(`std-score-${index}`).innerText = item.score;
                        heart.dataset.user = itemName;
                        heart.dataset.score = String(newScore);
                        if (initializedLikeScores.has(itemName) && previousScore !== undefined && newScore > previousScore) {
                            pulseHeart(heart, newScore - previousScore);
                        }
                        previousLikeScores.set(itemName, newScore);
                        initializedLikeScores.add(itemName);
                    });
                }
            } else if (widgetType === "topdonator") {
                const items = (data.topdonators || []).slice(0, maxUsers);
                if (donorDiaMuertos || catLove) {
                    if (content.children.length !== items.length) {
                        content.innerHTML = "";
                        items.forEach((item, index) => {
                            content.innerHTML += `<div class="toplikes-card" id="donor-card-${index}">
                                <span class="rank-number" id="donor-rank-num-${index}"></span><span class="rank-badge" id="donor-rank-badge-${index}"></span>
                                <div class="avatar-box"><div id="donor-crown-${index}"></div><img class="avatar-img" id="donor-avatar-${index}" src=""><div class="frame" id="donor-frame-${index}"></div></div>
                                <div class="user-info"><span class="user-name" id="donor-name-${index}"></span><span class="user-score"><span id="donor-coin-${index}">${catLove ? svgCatCoin() : svgDonorCoin()}</span><span id="donor-score-${index}"></span></span></div>
                            </div>`;
                        });
                    }
                    items.forEach((item, index) => {
                        document.getElementById(`donor-rank-num-${index}`).innerText = index + 1;
                        document.getElementById(`donor-rank-badge-${index}`).innerHTML = catLove ? svgCatPawRank(index + 1) : svgDonorMedal(index + 1);
                        document.getElementById(`donor-card-${index}`).className = `toplikes-card ${index === 0 ? 'top-one' : ''}`;
                        document.getElementById(`donor-crown-${index}`).innerHTML = index === 0 ? (catLove ? svgCatLoveCrown() : `<div class="svg-catrina-crown" style="top:-10px"><svg viewBox="0 0 116 58"><path d="M3 48 Q58 -8 113 48" fill="none" stroke="#d6a64b" stroke-width="5"/><g fill="#f05a4f" stroke="#6b263f" stroke-width=".7"><circle cx="24" cy="29" r="8"/><circle cx="45" cy="17" r="8"/><circle cx="65" cy="17" r="8"/><circle cx="86" cy="29" r="8"/></g><g fill="#f6c945"><circle cx="24" cy="29" r="3"/><circle cx="45" cy="17" r="3"/><circle cx="65" cy="17" r="3"/><circle cx="86" cy="29" r="3"/></g></svg></div>`) : "";
                        const avatarEl = document.getElementById(`donor-avatar-${index}`);
                        avatarEl.onerror = () => { avatarEl.onerror = null; avatarEl.src = 'https://www.tiktok.com/favicon.ico'; };
                        avatarEl.src = item.avatar || 'https://www.tiktok.com/favicon.ico';
                        document.getElementById(`donor-name-${index}`).innerText = item.name || "Usuario";
                        document.getElementById(`donor-score-${index}`).innerText = Number(item.score || 0).toLocaleString('es-ES');
                    });
                } else if (content.children.length !== items.length) {
                    content.innerHTML = "";
                    items.forEach((item, index) => {
                        content.innerHTML += `
                        <div class="toplikes-card" id="donor-card-${index}">
                            <span class="rank-number" id="donor-rank-num-${index}"></span>
                            <span class="rank-badge" id="donor-rank-badge-${index}"></span>
                            <div class="avatar-box">
                                <div id="donor-crown-${index}"></div>
                                <img class="avatar-img" id="donor-avatar-${index}" src="">
                                <div class="frame" id="donor-frame-${index}"></div>
                            </div>
                            <div class="user-info">
                                <span class="user-name" id="donor-name-${index}"></span>
                                <span class="user-score"><span class="heart-icon">🪙</span> <span id="donor-score-${index}"></span></span>
                            </div>
                        </div>`;
                    });
                }
                items.forEach((item, index) => {
                    document.getElementById(`donor-rank-num-${index}`).innerText = index + 1;
                    document.getElementById(`donor-rank-badge-${index}`).innerText =
                        index === 0 ? '🥇' : index === 1 ? '🥈' : index === 2 ? '🥉' : '⭐';
                    document.getElementById(`donor-card-${index}`).className =
                        `toplikes-card ${index === 0 ? 'top-one' : ''}`;
                    const frameClass = index === 0 ? "frame-gold" :
                        index === 1 ? "frame-silver" :
                        index === 2 ? "frame-bronze" : "frame-default";
                    document.getElementById(`donor-frame-${index}`).className = `frame ${frameClass}`;
                    document.getElementById(`donor-crown-${index}`).innerHTML =
                        index === 0 ? `<div class="crown">👑</div>` : "";
                    const avatarEl = document.getElementById(`donor-avatar-${index}`);
                    avatarEl.onerror = () => {
                        avatarEl.onerror = null;
                        avatarEl.src = 'https://www.tiktok.com/favicon.ico';
                    };
                    avatarEl.src = item.avatar || 'https://www.tiktok.com/favicon.ico';
                    document.getElementById(`donor-name-${index}`).innerText = item.name || "Usuario";
                    document.getElementById(`donor-score-${index}`).innerText =
                        Number(item.score || 0).toLocaleString('es-ES');
                });
            } else if (widgetType === "lastfollower") {
                if (data.last_follower) {
                    content.innerHTML = `<div class="single-box">👤 ${data.last_follower}</div>`;
                } else {
                    content.innerHTML = `<div class="single-box">Sin seguidores aún</div>`;
                }
            }

            // Compatibilidad con el evento explícito de Like.
            // El pulso principal ya se dispara por el cambio real del Top.
            const action = data.last_action;
            if (action && action.type === "like" && action.id !== lastLikeEventId) {
                lastLikeEventId = action.id;
                const targetName = String(action.name || "");
                const target = Array.from(document.querySelectorAll('.heart-icon'))
                    .find(h => h.dataset.user === targetName);
                if (target && !initializedLikeScores.has(targetName)) {
                    pulseHeart(target, action.likes_count || 1);
                }
            }
        };
        if (isPreview) evtSource.onmessage({data: "{}"});
    </script>
</body>
</html>
"""



HTML_MY_ACTIONS_WIDGET = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
    html, body {
        margin: 0;
        padding: 0;
        width: 100%;
        height: 100%;
        overflow: hidden;
        background: transparent;
        font-family: '{{ font_family }}', 'Segoe UI', sans-serif;
    }

    .stage {
        position: relative;
        width: 100%;
        min-height: 360px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: {{ text_color }};
    }

    .action {
        position: relative;
        z-index: 5;
        width: min({{ card_width }}px, 90vw);
        min-height: 300px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        text-align: center;
        padding: 18px 20px;
        box-sizing: border-box;
        background: {{ action_bg }};
        border-radius: 28px;
        opacity: 0;
        visibility: hidden;
        transform: translateY(16px) scale(.94);
    }

    .action.show {
        visibility: visible;
        animation: actionIn .45s ease both;
    }

    .action.hide {
        visibility: visible;
        animation: actionOut .35s ease forwards;
    }

    .avatar-wrap {
        position: relative;
        width: {{ avatar_size }}px;
        height: {{ avatar_size }}px;
        margin-bottom: 12px;
    }

    .avatar {
        width: 100%;
        height: 100%;
        object-fit: cover;
        border-radius: 50%;
        display: block;
        border: {{ avatar_border_width }}px solid {{ avatar_border }};
        border-radius: {{ avatar_radius }}%;
        box-shadow: 0 0 {{ glow_intensity }}px {{ accent_color }};
    }

    .name {
        max-width: 100%;
        font-size: {{ name_size }}px;
        line-height: 1.05;
        font-weight: 900;
        color: {{ accent_color }};
        text-shadow: 0 2px {{ shadow_blur }}px {{ shadow_color }};
        margin-bottom: 10px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .message-row {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 9px;
        max-width: 100%;
    }

    .message {
        max-width: 100%;
        font-size: {{ message_size }}px;
        line-height: 1.15;
        font-weight: 800;
        color: {{ text_color }};
        text-shadow: 0 2px {{ shadow_blur }}px {{ shadow_color }};
    }

    .particles {
        position: absolute;
        inset: 0;
        overflow: hidden;
        pointer-events: none;
        z-index: 2;
    }

    .particle {
        position: absolute;
        left: var(--x);
        bottom: -45px;
        font-size: var(--size);
        opacity: 0;
        animation: floatUp var(--duration) ease-out forwards;
        animation-delay: var(--delay);
        filter: drop-shadow(0 2px 4px {{ shadow_color }});
    }

    @keyframes floatUp {
        0%   { transform: translate3d(0, 0, 0) scale(.65) rotate(0deg); opacity: 0; }
        12%  { opacity: 1; }
        70%  { opacity: 1; }
        100% { transform: translate3d(var(--drift), -390px, 0) scale(1.15) rotate(var(--rot)); opacity: 0; }
    }

    @keyframes actionIn {
        from { opacity: 0; transform: translateY(16px) scale(.94); }
        to   { opacity: 1; transform: translateY(0) scale(1); }
    }

    @keyframes actionOut {
        from { opacity: 1; transform: translateY(0) scale(1); }
        to   { opacity: 0; transform: translateY(-10px) scale(.97); }
    }

    .event-badge {
        position: absolute;
        top: -8px;
        right: -8px;
        font-size: 24px;
        filter: drop-shadow(0 2px 4px {{ shadow_color }});
    }

    /* Clásico vectorial: transparencia total, geometría ornamental azul/turquesa/dorado. */
    .classic-mode .action { background:transparent !important; border:0; border-radius:0; box-shadow:none; min-height:0; padding:24px 20px 20px; }
    .classic-mode .avatar-wrap { isolation:isolate; margin-bottom:18px; }
    /* Clásico limpio: sin marco exterior ni aro secundario alrededor del avatar. */
    .classic-mode .avatar-wrap::before,
    .classic-mode .avatar-wrap::after { content:none !important; display:none !important; }
    /* El icono vectorial queda libre, sin borde circular ni aro alrededor. */
    .classic-mode .message-row .event-badge { border:0 !important; border-radius:0 !important; padding:0 !important; box-shadow:none !important; }
    .classic-mode .avatar { border-radius:{{ avatar_radius }}%; border:{{ avatar_border_width }}px solid {{ avatar_border }}; box-shadow:none !important; filter:none !important; }
    .classic-mode .name { color:{{ accent_color }}; text-shadow:2px 2px 0 {{ shadow_color }}, 3px 3px 0 rgba(0,0,0,.24); letter-spacing:.35px; }
    .classic-mode .message { color:{{ text_color }}; text-shadow:2px 2px 0 {{ shadow_color }}, 3px 3px 0 rgba(0,0,0,.22); max-width:340px; }
    .classic-mode .message-row .event-badge { position:static; flex:0 0 30px; width:30px; height:30px; display:flex; align-items:center; justify-content:center; box-sizing:border-box; border:1px solid {{ badge_border }}; border-radius:50%; padding:3px; width:{{ icon_size }}px; height:{{ icon_size }}px; flex-basis:{{ icon_size }}px; filter:none; }
    .classic-mode .message-row .event-badge svg { display:block; width:100%; height:100%; overflow:visible; }
    .classic-mode .particle { display:flex; align-items:center; justify-content:center; filter:none; }
    .classic-mode .particle svg { width:1.5em; height:1.5em; overflow:visible; }
    @keyframes classicOrbit { to { transform:rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .classic-mode *, .classic-mode *::before { animation-duration:.01ms !important; animation-iteration-count:1 !important; } }

    /* CatLove: marco suave, gatito vectorial, detalles de huellitas y corazones. */
    .catlove-mode .stage { min-height:330px; }
    .catlove-mode .action { background:transparent !important; border:0 !important; box-shadow:none !important; border-radius:0; min-height:0; padding:22px 18px; }
    .catlove-mode .avatar-wrap { margin-bottom:16px; isolation:isolate; }
    /* Orejitas CatLove simples: exterior blanco e interior rosa pastel. */
    .catlove-mode .avatar-wrap::before,
    .catlove-mode .avatar-wrap::after {
        content:"";
        position:absolute;
        top:-20%;
        width:37%;
        height:37%;
        z-index:0;
        pointer-events:none;
        background-repeat:no-repeat;
        background-position:center;
        background-size:contain;
        filter:drop-shadow(0 2px 2px rgba(75,48,96,.16));
    }
    .catlove-mode .avatar-wrap::before {
        left:5%;
        transform:rotate(-9deg);
        background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 110'%3E%3Cpath d='M8 103 Q12 61 27 22 Q39 -4 55 12 Q76 38 94 103 Q69 91 51 92 Q29 92 8 103Z' fill='%23ffffff' stroke='%23f4eaf7' stroke-width='4' stroke-linejoin='round'/%3E%3Cpath d='M25 88 Q31 54 43 29 Q49 17 58 31 Q74 56 82 89 Q64 81 52 82 Q38 82 25 88Z' fill='%23f4a9cc'/%3E%3C/svg%3E");
    }
    .catlove-mode .avatar-wrap::after {
        right:5%;
        transform:scaleX(-1) rotate(-9deg);
        background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 110'%3E%3Cpath d='M8 103 Q12 61 27 22 Q39 -4 55 12 Q76 38 94 103 Q69 91 51 92 Q29 92 8 103Z' fill='%23ffffff' stroke='%23f4eaf7' stroke-width='4' stroke-linejoin='round'/%3E%3Cpath d='M25 88 Q31 54 43 29 Q49 17 58 31 Q74 56 82 89 Q64 81 52 82 Q38 82 25 88Z' fill='%23f4a9cc'/%3E%3C/svg%3E");
    }
    .catlove-mode .avatar { position:relative; z-index:1; border:0 !important; outline:0 !important; outline-offset:0; box-shadow:none !important; }
    .catlove-mode .name { color:#ffc6e2 !important; text-shadow:0 1px 0 rgba(91,62,117,.88),0 0 8px rgba(255,185,221,.28) !important; }
    .catlove-mode .message { color:#f4eaff !important; text-shadow:0 1px 2px rgba(76,55,101,.82) !important; max-width:340px; }
    .catlove-mode .event-badge { position:static; display:flex; align-items:center; justify-content:center; width:{{ icon_size }}px; height:{{ icon_size }}px; flex:0 0 {{ icon_size }}px; border:0 !important; border-radius:0; background:transparent !important; color:#ffd5e9; filter:none; box-shadow:none !important; }
    .catlove-mode .particle { filter:none; color:#ffc1df; text-shadow:0 1px 3px rgba(55,35,82,.34); }
    .catlove-mode .catlove-action-deco { position:absolute; width:42px; height:42px; right:-13px; top:-18px; pointer-events:none; animation:catPeek .7s ease-out both; }
    @keyframes catloveActionIn { from{opacity:0;transform:translateY(12px) scale(.96)} to{opacity:1;transform:translateY(0) scale(1)} }
    .catlove-mode .action.show { animation:catloveActionIn .48s cubic-bezier(.2,.75,.25,1) both; }
    @media (prefers-reduced-motion:reduce) { .catlove-mode *, .catlove-mode *::before { animation:none !important; transition:none !important; } }

    /* Halloween: entrada "cortina encantada". La silueta se revela desde el centro hacia los lados; sin tarjeta ni portal. */
    .halloween-mode .stage { min-height:350px; overflow:visible; }
    .halloween-mode .action { background:transparent !important; border-radius:0; min-height:0; padding:20px 18px 16px; width:min({{ card_width }}px, 94vw); gap:0; transform-origin:50% 50%; }
    .halloween-mode .action.show { animation: hauntedCurtain .78s cubic-bezier(.18,.72,.18,1) both; }
    .halloween-mode .avatar-wrap { isolation:isolate; margin-bottom:17px; filter:drop-shadow(0 3px 5px rgba(15,8,25,.18)); }
    .halloween-mode .avatar-wrap::before { content:""; position:absolute; inset:-10px; border:2px solid #9d77d7; border-radius:50%; background:conic-gradient(from 0deg,transparent 0 8%,#a98ae8 8% 9%,transparent 9% 23%,#ff9c52 23% 24%,transparent 24% 42%,#a98ae8 42% 43%,transparent 43% 62%,#ff9c52 62% 63%,transparent 63% 82%,#a98ae8 82% 83%,transparent 83%); opacity:.92; z-index:-2; }
    /* Un relámpago fino rodea el retrato una sola vez; no invade la foto. */
    .halloween-mode .action.show .avatar-wrap::after { content:""; position:absolute; inset:-18px; z-index:0; pointer-events:none; border-radius:50%; border:2px solid transparent; border-left-color:#bda1ff; border-right-color:#ff9e50; opacity:0; transform:scale(.88) rotate(-24deg); animation:witchFlash .72s .08s ease-out both; }
    .halloween-mode .action.show .avatar { animation:portraitMaterialize .62s .06s cubic-bezier(.2,.75,.25,1) both; }
    .halloween-mode .action.show .name { animation:nameArrive .42s .2s both, nameGlow 2.8s .7s ease-in-out infinite; }
    .halloween-mode .action.show .message { animation:messageArrive .42s .3s both; }
    .halloween-mode .event-badge { display:none !important; }
    .halloween-mode .avatar { position:relative; z-index:1; border:3px solid #ffe09a; outline:2px solid #57346b; outline-offset:3px; box-shadow:0 0 0 6px rgba(37,23,47,.28), 0 0 24px rgba(255,164,71,.3); }
    .halloween-mode .event-badge { top:-12px; right:-13px; min-width:30px; height:30px; display:flex; align-items:center; justify-content:center; border:1px solid #ffe09a; border-radius:50%; background:linear-gradient(145deg,#5b3470,#2b1b3d); color:#ffe38a; font-size:18px; box-shadow:0 0 0 3px rgba(47,27,62,.6),0 0 13px rgba(255,190,88,.25); }
    .halloween-mode .message-row .event-badge { display:none !important; }
    .halloween-mode .name { color:#ffe08a; -webkit-text-stroke:.35px #42224f; text-shadow:0 2px 0 #39203f, 0 0 13px rgba(255,143,55,.38); margin-top:3px; margin-bottom:9px; letter-spacing:.6px; animation:nameGlow 2.8s ease-in-out infinite; }
    /* Sin tarjeta de color: solo texto y decoraciones flotantes sobre transparencia. */
    .halloween-mode .action, .halloween-mode .message { background:transparent !important; border:0 !important; box-shadow:none !important; backdrop-filter:none !important; -webkit-backdrop-filter:none !important; }
    .halloween-mode .message { color:#fff8e9; text-shadow:0 2px 0 #39203f; max-width:330px; padding:6px 4px; border-radius:0; }
    .halloween-deco { position:absolute; pointer-events:none; z-index:4; overflow:visible; }
    .halloween-spark { position:absolute; z-index:3; pointer-events:none; color:#ffe38a; font-size:18px; animation:twinkle 1.7s ease-in-out infinite; }
    .halloween-mode .avatar-wrap .orbit-dot { position:absolute; width:6px; height:6px; border-radius:50%; background:#a9e79b; top:50%; left:50%; box-shadow:0 0 9px currentColor; animation:orbitDot 4.5s linear infinite; z-index:0; }
    .halloween-mode .avatar-wrap .orbit-dot.dot-two { background:#ff9db8; animation-delay:-2.2s; }
    #cat-deco { width:66px; height:60px; right:-24px; top:-26px; display:none; animation:catPeek .75s cubic-bezier(.2,.8,.2,1) both; filter:drop-shadow(0 2px 0 #291b35); }
    #witch-deco { width:84px; height:58px; left:50%; top:-35px; transform:translateX(-50%); display:none; filter:drop-shadow(0 2px 0 #291b35); animation:hatBounce .65s ease-out both; }
    #spider-deco { width:49px; height:67px; right:-17px; top:-22px; display:none; transform-origin:top center; filter:drop-shadow(0 2px 0 #291b35); animation:spiderDrop .7s ease-out both, spiderSway 2s ease-in-out .7s infinite; }
    .halloween-mode .particle { bottom:auto; display:flex; align-items:center; justify-content:center; filter:drop-shadow(0 1px 1px rgba(28,15,37,.45)); animation-name:hauntFloat; }
    .halloween-mode .particle svg { overflow:visible; }
    .halloween-mode.event-follow .avatar-wrap::before { border-color:#e9a54d; }
    .halloween-mode.event-like .avatar-wrap::before, .halloween-mode.event-tap .avatar-wrap::before, .halloween-mode.event-taps .avatar-wrap::before { border-color:#a98ae8; }
    .halloween-mode.event-gift .avatar-wrap::before { border-color:#8fcf91; }
    @keyframes hauntFloat { 0%{transform:translate(0,0) rotate(0) scale(.55);opacity:0} 12%{opacity:1} 72%{opacity:1} 100%{transform:translate(var(--drift),var(--rise)) rotate(var(--rot)) scale(1.08);opacity:0} }
    @keyframes catPeek { from{opacity:0;transform:translate(10px,-8px) rotate(12deg) scale(.8)} to{opacity:1;transform:translate(0,0) rotate(0) scale(1)} }
    @keyframes hatBounce { 0%{opacity:0;translate:0 8px;rotate:-9deg} 70%{opacity:1;translate:0 -3px;rotate:3deg} 100%{opacity:1;translate:0 0;rotate:0} }
    @keyframes spiderDrop { from{opacity:0;transform:translateY(-18px) scale(.8)} to{opacity:1;transform:translateY(0) scale(1)} }
    @keyframes spiderSway { 0%,100%{rotate:-4deg} 50%{rotate:5deg} }
    @keyframes frameTurn { to { transform:rotate(360deg); } }
    @keyframes hauntedCurtain {
        0% { opacity:0; clip-path:inset(0 48% 0 48%); filter:brightness(.45) saturate(.65); }
        32% { opacity:1; filter:brightness(1.45) saturate(1.25); }
        68% { clip-path:inset(0 3% 0 3%); filter:brightness(.92) saturate(1.08); }
        100% { opacity:1; clip-path:inset(0 0 0 0); filter:brightness(1) saturate(1); }
    }
    @keyframes witchFlash {
        0% { opacity:0; transform:scale(.78) rotate(-24deg); }
        24% { opacity:.95; }
        58% { opacity:.72; transform:scale(1.04) rotate(8deg); }
        100% { opacity:0; transform:scale(1.16) rotate(22deg); }
    }
    @keyframes portraitMaterialize {
        0% { opacity:.25; transform:translateY(9px) scale(.94); filter:brightness(.35) grayscale(.7); }
        42% { opacity:1; filter:brightness(1.35) grayscale(.15); }
        100% { opacity:1; transform:translateY(0) scale(1); filter:brightness(1) grayscale(0); }
    }
    @keyframes nameArrive { from { opacity:0; transform:translateY(8px); } to { opacity:1; transform:translateY(0); } }
    @keyframes messageArrive { from { opacity:0; transform:translateY(7px); } to { opacity:1; transform:translateY(0); } }
    @keyframes twinkle { 0%,100%{opacity:.58;transform:scale(.88)} 50%{opacity:1;transform:scale(1.15)} }
    @keyframes nameGlow { 0%,100%{text-shadow:0 2px 0 #39203f,0 0 8px rgba(255,143,55,.2)} 50%{text-shadow:0 2px 0 #39203f,0 0 16px rgba(255,191,91,.58)} }
    @keyframes orbitDot { from{transform:rotate(0deg) translateX(calc({{ avatar_size }}px * .67)) rotate(0deg)} to{transform:rotate(360deg) translateX(calc({{ avatar_size }}px * .67)) rotate(-360deg)} }
    @media (prefers-reduced-motion: reduce) { .halloween-mode *, .halloween-mode *::before { animation-duration:.01ms !important; animation-iteration-count:1 !important; } }

    /* NAVIDAD: cada acción tiene un adorno distinto. */
    .navidad-mode .stage { min-height:360px; overflow:visible; }
    .navidad-mode .action {
        background:transparent !important; border:0 !important; box-shadow:none !important;
        border-radius:0; min-height:0; padding:24px 18px 18px; gap:0;
    }
    .navidad-mode .avatar-wrap {
        width:{{ avatar_size }}px; height:{{ avatar_size }}px;
        margin-bottom:18px; display:flex; align-items:center; justify-content:center;
        isolation:isolate; overflow:visible;
    }
    .navidad-mode .avatar {
        position:relative; z-index:1; width:100%; height:100%;
        object-fit:cover; display:block; border:0 !important;
        box-shadow:none !important; outline:none !important;
    }
    .navidad-mode .name {
        background:linear-gradient(100deg,#fff2b8 0%,#e8bd50 18%,#f7f0d4 34%,#e84b55 51%,#fff0b0 68%,#35a86b 84%,#fff0b0 100%);
        background-size:220% 100%; background-position:0% 50%;
        -webkit-background-clip:text; background-clip:text; color:transparent !important;
        -webkit-text-fill-color:transparent; font-weight:900; letter-spacing:.65px;
        -webkit-text-stroke:.35px rgba(111,65,24,.7);
        text-shadow:0 2px 0 rgba(16,65,43,.85),0 0 10px rgba(247,211,117,.38) !important;
        filter:drop-shadow(0 1px 1px rgba(15,48,31,.55));
        animation:navidadTextShimmer 5s ease-in-out infinite;
        margin-bottom:9px;
    }
    .navidad-mode .message {
        background:linear-gradient(100deg,#fff9df 0%,#e7c15d 24%,#fffdf1 42%,#f18b91 58%,#fff9df 74%,#8fe0ad 100%);
        background-size:200% 100%;
        -webkit-background-clip:text; background-clip:text; color:transparent !important;
        -webkit-text-fill-color:transparent; font-weight:850;
        -webkit-text-stroke:.2px rgba(72,49,22,.45);
        text-shadow:0 1px 0 rgba(17,65,43,.8),0 0 7px rgba(255,239,190,.28) !important;
        max-width:340px;
        animation:navidadTextShimmer 7s ease-in-out infinite reverse;
    }
    .navidad-mode .event-badge { display:none !important; }
    .navidad-mode .message-row { gap:0; }
    /* Nuevo seguidor: esfera roja/dorada con el avatar dentro. */
    .navidad-mode.event-follow .avatar {
        border-radius:50% !important;
        border:5px solid var(--bauble-color, #f4d27d) !important;
        outline:3px solid var(--bauble-dark, #a92336); outline-offset:3px;
        box-shadow:0 0 0 6px color-mix(in srgb, var(--bauble-color, #f4d27d) 30%, transparent),
                   0 0 22px var(--bauble-glow, rgba(244,210,125,.65)) !important;
        background:var(--bauble-color, #f4d27d);
        clip-path:circle(49% at 50% 50%);
    }
    .navidad-mode.event-follow .avatar-wrap::before {
        content:""; position:absolute; z-index:2; top:-13%; left:39%;
        width:22%; height:17%; border-radius:5px 5px 2px 2px;
        background:linear-gradient(90deg,#c99b45,#fff0b1 48%,#b47b2d);
        border:1px solid #8d6428; pointer-events:none;
    }
    .navidad-mode.event-follow .avatar-wrap::after {
        content:""; position:absolute; z-index:3; top:-21%; left:43%;
        width:14%; height:12%; border:3px solid #e9c66f;
        border-bottom:0; border-radius:12px 12px 0 0; pointer-events:none;
    }
    .navidad-mode.event-follow .avatar-wrap {
        animation:navidadBauble .85s ease-out both;
        border-radius:50%;
        background:radial-gradient(circle at 30% 22%,rgba(255,255,255,.28),transparent 34%),
                   color-mix(in srgb, var(--bauble-color, #d52f45) 20%, transparent);
    }
    /* Taps: estrella navideña con el avatar recortado dentro de la silueta. */
    .navidad-mode.event-like .avatar,
    .navidad-mode.event-tap .avatar,
    .navidad-mode.event-taps .avatar {
        border:4px solid #f4d27d !important;
        clip-path:polygon(50% 0%,61% 31%,94% 20%,75% 49%,96% 78%,64% 72%,50% 100%,36% 72%,4% 78%,25% 49%,6% 20%,39% 31%);
        filter:drop-shadow(0 0 8px rgba(255,213,105,.55));
    }
    .navidad-mode.event-like .avatar-wrap,
    .navidad-mode.event-tap .avatar-wrap,
    .navidad-mode.event-taps .avatar-wrap {
        position:relative; isolation:isolate; overflow:visible;
        animation:navidadStarPop .65s cubic-bezier(.2,.8,.2,1) both;
        filter:drop-shadow(0 5px 5px rgba(20,35,25,.28));
    }
    /* Marco de estrella dorada: doble contorno, reflejos y halo cálido. */
    .navidad-mode.event-like .avatar-wrap::before,
    .navidad-mode.event-tap .avatar-wrap::before,
    .navidad-mode.event-taps .avatar-wrap::before {
        content:""; position:absolute; z-index:0; inset:-11%;
        clip-path:polygon(50% 0%,61% 29%,94% 18%,75% 47%,98% 76%,65% 72%,50% 100%,35% 72%,2% 76%,25% 47%,6% 18%,39% 29%);
        background:
          radial-gradient(ellipse at 35% 19%,rgba(255,255,255,.95),transparent 23%),
          linear-gradient(145deg,#fff9cf 0%,#f8d66f 24%,#bd7a20 48%,#ffe9a0 68%,#b8781e 100%);
        filter:drop-shadow(0 0 5px rgba(255,218,112,.8)) drop-shadow(0 0 13px rgba(255,184,61,.48));
    }
    .navidad-mode.event-like .avatar-wrap::after,
    .navidad-mode.event-tap .avatar-wrap::after,
    .navidad-mode.event-taps .avatar-wrap::after {
        content:"✦"; position:absolute; z-index:2; top:-16%; right:-13%;
        color:#fff5bd; font-size:clamp(17px,2.2vw,25px); line-height:1;
        text-shadow:0 0 5px #ffcf55,0 0 12px rgba(255,204,75,.9);
        animation:navidadStarSparkle 1.35s ease-in-out infinite;
        pointer-events:none;
    }
    .navidad-mode.event-like .avatar,
    .navidad-mode.event-tap .avatar,
    .navidad-mode.event-taps .avatar {
        z-index:1; border:3px solid #fff0ae !important;
        clip-path:polygon(50% 3%,60% 29%,91% 19%,74% 47%,94% 74%,64% 70%,50% 96%,36% 70%,6% 74%,26% 47%,9% 19%,40% 29%);
        filter:drop-shadow(0 0 3px rgba(255,246,195,.85));
    }
    /* Regalo: no se carga ni se enseña el avatar; la figura se dibuja en CSS. */
    .navidad-mode.event-gift .avatar { display:none !important; }
    .navidad-mode.event-gift .avatar-wrap {
        width:{{ avatar_size }}px; height:{{ avatar_size }}px;
        position:relative; isolation:isolate; overflow:visible;
        filter:drop-shadow(0 7px 5px rgba(20,35,25,.32));
        animation:navidadGiftIn .65s cubic-bezier(.2,.8,.2,1) both;
    }
    /* Cuerpo de la caja: laterales, cinta central, brillo y pequeños adornos. */
    .navidad-mode.event-gift .avatar-wrap::before {
        content:""; position:absolute; z-index:1; left:13%; top:36%; width:74%; height:54%;
        box-sizing:border-box; border:3px solid #f7dc91; border-radius:5px 5px 9px 9px;
        background:
          linear-gradient(90deg,transparent 0 39%,#f7d879 39% 47%,#fff1b6 47% 53%,#d39b3e 53% 61%,transparent 61%),
          radial-gradient(circle at 17% 27%,#fff0b4 0 2px,transparent 3px),
          radial-gradient(circle at 82% 72%,#fff0b4 0 2px,transparent 3px),
          linear-gradient(110deg,rgba(255,255,255,.28),transparent 34%),
          linear-gradient(135deg,#f04a55 0%,#c5233d 52%,#86182f 100%);
        box-shadow:inset 0 0 0 2px rgba(255,255,255,.16),inset -7px 0 12px rgba(65,5,22,.2);
    }
    /* Tapa ancha y lazo dorado visible sobre la caja. */
    .navidad-mode.event-gift .avatar-wrap::after {
        content:"🎀"; position:absolute; z-index:2; left:7%; top:17%; width:86%; height:31%;
        box-sizing:border-box; display:flex; align-items:center; justify-content:center;
        padding-bottom:9%; font-size:clamp(25px, 3.2vw, 39px); line-height:1;
        color:#fff0b1; text-shadow:0 2px 1px #8a5520,0 0 5px rgba(255,232,158,.65);
        border:3px solid #f7dc91; border-radius:6px;
        background:
          linear-gradient(90deg,transparent 0 42%,#e4b64f 42% 47%,#fff0b1 47% 53%,#c48a31 53% 58%,transparent 58%),
          linear-gradient(180deg,#fff0b1 0%,#e3b653 22%,#bd8430 100%);
        box-shadow:0 3px 0 #7e5426,inset 0 1px 2px rgba(255,255,255,.8);
    }
    .navidad-mode.event-gift .name { color:#ffe09a !important; }
    .navidad-mode .particle { filter:none !important; text-shadow:0 1px 3px rgba(20,55,38,.35); }
    @keyframes navidadTextShimmer { 0%,100%{background-position:0% 50%} 50%{background-position:100% 50%} }
    @keyframes navidadBauble { 0%{transform:translateY(-12px) rotate(-12deg) scale(.8);opacity:0} 65%{transform:translateY(2px) rotate(5deg) scale(1.04);opacity:1} 100%{transform:translateY(0) rotate(0) scale(1);opacity:1} }
    @keyframes navidadStarPop { 0%{transform:scale(.55) rotate(-18deg);opacity:0} 70%{transform:scale(1.12) rotate(7deg);opacity:1} 100%{transform:scale(1) rotate(0);opacity:1} }\n    @keyframes navidadStarSparkle { 0%,100%{transform:scale(.72) rotate(-12deg);opacity:.62} 50%{transform:scale(1.18) rotate(18deg);opacity:1} }
    @keyframes navidadGiftIn { 0%{transform:translateY(18px) scale(.65) rotate(-8deg);opacity:0} 70%{transform:translateY(-3px) scale(1.08) rotate(3deg);opacity:1} 100%{transform:translateY(0) scale(1) rotate(0);opacity:1} }
    @media (prefers-reduced-motion:reduce) { .navidad-mode *, .navidad-mode *::before { animation-duration:.01ms !important; animation-iteration-count:1 !important; } }
</style>
</head>
<body>
<div class="stage">
    <div class="particles" id="particles"></div>
    <div class="action" id="action">
        <div class="avatar-wrap">
            <img class="avatar" id="avatar" src="https://www.tiktok.com/favicon.ico">
            <svg class="halloween-deco" id="cat-deco" viewBox="0 0 80 72" aria-label="Gatito negro adorable">
              <path d="M18 25 L13 4 L31 15 Q40 11 49 15 L67 4 L63 27 Q72 40 63 53 Q53 65 38 61 Q21 62 14 49 Q8 37 18 25Z" fill="#171522" stroke="#f6a64b" stroke-width="2" stroke-linejoin="round"/>
              <path d="M19 16 L29 22 M61 16 L51 22" stroke="#e88b9a" stroke-width="4" stroke-linecap="round"/>
              <ellipse cx="29" cy="36" rx="5" ry="7" fill="#b9ef80"/><ellipse cx="51" cy="36" rx="5" ry="7" fill="#b9ef80"/><ellipse cx="29" cy="36" rx="1.5" ry="4" fill="#171522"/><ellipse cx="51" cy="36" rx="1.5" ry="4" fill="#171522"/>
              <path d="M36 45 Q40 49 44 45 L40 42Z" fill="#ff9aa8"/><path d="M40 48 Q35 54 30 49 M40 48 Q45 54 50 49" fill="none" stroke="#fff0d6" stroke-width="1.6" stroke-linecap="round"/>
              <path d="M24 45 L7 42 M24 49 L8 52 M56 45 L73 42 M56 49 L72 52" stroke="#fff0d6" stroke-width="1.3" stroke-linecap="round"/>
              <path d="M26 59 Q40 68 54 59" fill="none" stroke="#f6a64b" stroke-width="2"/>
              <path d="M18 53 Q15 61 23 63 L30 61 M62 53 Q65 61 57 63 L50 61" fill="#171522" stroke="#f6a64b" stroke-width="2" stroke-linecap="round"/>
              <path d="M36 60 L40 65 L44 60Z" fill="#f6a64b" stroke="#542c56" stroke-width="1"/>
            </svg>
            <svg class="halloween-deco" id="witch-deco" viewBox="0 0 100 65" aria-label="Sombrero de bruja vectorial">
              <path d="M10 48 Q48 37 89 48 L86 56 Q48 49 13 56Z" fill="#352044" stroke="#f6a64b" stroke-width="2"/>
              <path d="M31 45 L49 4 Q52 -1 55 6 L76 46Z" fill="#21172f" stroke="#f6a64b" stroke-width="2" stroke-linejoin="round"/>
              <path d="M39 28 Q53 35 64 27 L69 40 Q52 46 34 39Z" fill="#a33c78" stroke="#f6a64b" stroke-width="1.5"/>
              <path d="M49 16 L54 22 L60 17 L58 25 L65 28 L57 31 L56 38 L51 32 L44 35 L47 28 L42 23 L49 23Z" fill="#ffd45f"/>
              <circle cx="25" cy="45" r="2" fill="#ffd45f"/><circle cx="79" cy="46" r="2" fill="#ffd45f"/>
              <path d="M20 51 Q48 57 80 51" fill="none" stroke="#a7df83" stroke-width="1.5" stroke-dasharray="2 3"/>
              <circle cx="51" cy="7" r="2" fill="#fff0d6"/>
            </svg>
            <svg class="halloween-deco" id="spider-deco" viewBox="0 0 60 84" aria-label="Arañita adorable">
              <path d="M30 0 V22" stroke="#f6a64b" stroke-width="1.8"/>
              <g stroke="#21172f" stroke-width="3.5" stroke-linecap="round" fill="none"><path d="M19 36 L8 28 L4 36 M17 43 L5 44 L3 53 M20 49 L11 60 L15 67 M41 36 L52 28 L56 36 M43 43 L55 44 L57 53 M40 49 L49 60 L45 67"/></g>
              <circle cx="30" cy="43" r="17" fill="#30213c" stroke="#f6a64b" stroke-width="2"/><circle cx="24" cy="40" r="4" fill="#fff0d6"/><circle cx="36" cy="40" r="4" fill="#fff0d6"/><circle cx="25" cy="41" r="1.8" fill="#21172f"/><circle cx="35" cy="41" r="1.8" fill="#21172f"/><path d="M25 49 Q30 54 35 49" fill="none" stroke="#ff9aa8" stroke-width="2" stroke-linecap="round"/><circle cx="20" cy="47" r="3" fill="#ed7992" opacity=".8"/><circle cx="40" cy="47" r="3" fill="#ed7992" opacity=".8"/><path d="M19 30 Q30 22 41 30" fill="none" stroke="#a7df83" stroke-width="1.5" stroke-dasharray="2 2"/>
            </svg>
        </div>
        <div class="name" id="name">TikTok</div>
        <div class="message-row">
            <div class="event-badge" id="badge" aria-hidden="true"></div>
            <div class="message" id="message">Esperando una interacción...</div>
        </div>
    </div>
</div>

<script>
const isPreview = new URLSearchParams(location.search).get("preview") === "1";
const isHalloween = {{ 'true' if design == 'myactions_halloween' else 'false' }};
const isNavidad = {{ 'true' if design == 'myactions_navidad' else 'false' }};
const isCatLove = {{ 'true' if design == 'catlove' else 'false' }};
const source = isPreview ? {onmessage:null} : new EventSource("/stream");
const avatar = document.getElementById("avatar");
const avatarWrap = document.querySelector(".avatar-wrap");
const nameEl = document.getElementById("name");
const messageEl = document.getElementById("message");
const badge = document.getElementById("badge");
const action = document.getElementById("action");
const particles = document.getElementById("particles");
const catDeco = document.getElementById("cat-deco");
const witchDeco = document.getElementById("witch-deco");
const spiderDeco = document.getElementById("spider-deco");
if (isHalloween) document.body.classList.add("halloween-mode");
else if (isNavidad) document.body.classList.add("navidad-mode");
else if (isCatLove) document.body.classList.add("catlove-mode");
else document.body.classList.add("classic-mode");

let lastActionId = "";
let hideTimer = null;
const ACTION_VISIBLE_MS = {{ action_duration }};

function hideAction() {
    document.body.classList.remove("event-follow", "event-like", "event-tap", "event-taps", "event-gift");
    if (hideTimer) {
        clearTimeout(hideTimer);
        hideTimer = null;
    }
    action.className = "action hide";
    particles.innerHTML = "";
    setHalloweenDecoration("");
    setTimeout(() => {
        if (!action.classList.contains("show")) {
            action.className = "action";
        }
    }, 380);
}

function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({
        "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#039;"
    }[c]));
}

function svgParticle(kind) {
    const common = 'stroke-linecap="round" stroke-linejoin="round"';
    if (kind === "star") return `<svg viewBox="0 0 40 40" width="1em" height="1em"><path d="M20 2 L24 14 L37 15 L27 23 L30 36 L20 29 L9 36 L13 23 L3 15 L16 14Z" fill="#ffe17a" stroke="#f28b35" stroke-width="2" ${common}/></svg>`;
    if (kind === "bat") return `<svg viewBox="0 0 50 32" width="1.5em" height="1em"><path d="M25 13 Q19 2 9 4 L11 13 L2 9 L5 25 L15 20 L21 28 L25 23 L29 28 L35 20 L45 25 L48 9 L39 13 L41 4 Q31 2 25 13Z" fill="#30213f" stroke="#f6a64b" stroke-width="1.5" ${common}/><circle cx="21" cy="17" r="1.5" fill="#ffe17a"/><circle cx="29" cy="17" r="1.5" fill="#ffe17a"/></svg>`;
    if (kind === "candy") return `<svg viewBox="0 0 48 34" width="1.5em" height="1em"><path d="M4 9 L15 13 L15 23 L4 27 L8 18Z M44 9 L33 13 L33 23 L44 27 L40 18Z" fill="#a7df83" stroke="#352044" stroke-width="1.5" ${common}/><rect x="13" y="10" width="22" height="16" rx="5" fill="#ff8c42" stroke="#542c56" stroke-width="1.5"/><path d="M18 11 L23 25 M27 11 L32 25" stroke="#fff0d6" stroke-width="3"/></svg>`;
    return `<svg viewBox="0 0 40 40" width="1em" height="1em"><path d="M20 3 C12 3 7 12 10 19 L8 29 L15 27 L20 32 L25 27 L32 29 L30 19 C33 12 28 3 20 3Z" fill="#ff9b42" stroke="#542c56" stroke-width="2"/><path d="M16 5 Q12 13 16 22 M24 5 Q28 13 24 22" stroke="#ffd17a" stroke-width="2" fill="none"/><path d="M17 16 L19 18 M23 18 L25 16" stroke="#352044" stroke-width="2"/></svg>`;
}

function svgClassicIcon(kind) {
    const start = '<svg viewBox="0 0 40 40" role="img" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">';
    const end = '</svg>';
    const paths = {
        like: '<path d="M7 21 L7 34 H14 V21Z M14 21 L21 9 Q24 5 26 9 L24 17 H32 Q36 17 34 22 L30 32 Q29 34 26 34 H14Z" fill="#42dfd0" stroke="#173653" stroke-width="2" stroke-linejoin="round"/><path d="M10 24 V31" stroke="#e8fbff" stroke-width="1.5" stroke-linecap="round"/>',
        heart: '<path d="M20 34 C16 30 5 22 5 14 C5 5 16 3 20 12 C24 3 35 5 35 14 C35 22 24 30 20 34Z" fill="#ef6685" stroke="#7e3158" stroke-width="2"/><path d="M11 13 Q12 8 17 10" fill="none" stroke="#ffd5df" stroke-width="2" stroke-linecap="round"/>',
        gift: '<path d="M7 17 H33 V34 H7Z" fill="#4b91d9" stroke="#173653" stroke-width="2"/><path d="M5 12 H35 V19 H5Z" fill="#f1cf78" stroke="#173653" stroke-width="2"/><path d="M20 12 V34" stroke="#f1cf78" stroke-width="4"/><path d="M20 12 C7 13 7 3 14 4 Q19 5 20 12 C21 5 29 2 31 7 Q33 13 20 12Z" fill="#42dfd0" stroke="#173653" stroke-width="1.6"/>',
        diamond: '<path d="M10 5 H30 L37 15 L20 36 L3 15Z" fill="#42dfd0" stroke="#173653" stroke-width="2"/><path d="M3 15 H37 M10 5 L16 15 L20 36 L24 15 L30 5" fill="none" stroke="#e7ffff" stroke-width="1.5"/>',
        coin: '<circle cx="20" cy="20" r="16" fill="#f1cf78" stroke="#805b25" stroke-width="2"/><circle cx="20" cy="20" r="12" fill="none" stroke="#fff0bc" stroke-width="1.5"/><path d="M24 12 Q14 9 14 17 Q14 21 22 22 Q28 24 25 29 Q21 33 14 28 M20 9 V32" fill="none" stroke="#805b25" stroke-width="2" stroke-linecap="round"/>',
        user: '<circle cx="20" cy="13" r="7" fill="#42dfd0" stroke="#173653" stroke-width="2"/><path d="M6 34 Q7 22 20 22 Q33 22 34 34Z" fill="#4b91d9" stroke="#173653" stroke-width="2"/>',
        plus: '<circle cx="20" cy="20" r="16" fill="#42dfd0" stroke="#173653" stroke-width="2"/><path d="M20 11 V29 M11 20 H29" stroke="#fff" stroke-width="4" stroke-linecap="round"/>',
        share: '<circle cx="10" cy="20" r="5" fill="#f1cf78" stroke="#173653" stroke-width="2"/><circle cx="30" cy="9" r="5" fill="#42dfd0" stroke="#173653" stroke-width="2"/><circle cx="30" cy="31" r="5" fill="#4b91d9" stroke="#173653" stroke-width="2"/><path d="M14 18 L25 11 M14 22 L25 29" stroke="#f5f8ff" stroke-width="3"/>',
        spark: '<path d="M20 2 L24 15 L38 20 L24 24 L20 38 L16 24 L2 20 L16 15Z" fill="#f1cf78" stroke="#b27b31" stroke-width="1.5"/><circle cx="30" cy="8" r="2" fill="#42dfd0"/>',
        star: '<path d="M20 3 L24 15 L37 15 L27 23 L31 36 L20 28 L9 36 L13 23 L3 15 L16 15Z" fill="#f1cf78" stroke="#805b25" stroke-width="1.8"/>'
    };
    return start + (paths[kind] || paths.spark) + end;
}

function svgActionBadge(type) {
    const kind = type === "follow" ? "user" : type === "gift" ? "gift" : type === "share" ? "share" : "heart";
    return `<span class="classic-badge-icon">${svgClassicIcon(kind)}</span>`;
}

function particleSet(type) {
    if (isNavidad) {
        if (type === "gift") return ["🎁", "❄️", "✨", "🎀"];
        if (type === "follow") return ["🔴", "❄️", "✨", "🟡"];
        if (type === "like" || type === "tap" || type === "taps") return ["⭐", "✨", "❄️", "🌟"];
        return ["❄️", "✨", "🎄"];
    }
    if (isCatLove) {
        if (type === "gift") return ["💗", "🐾", "🎀"];
        if (type === "follow") return ["🐾", "💜", "🐱"];
        if (type === "share") return ["🎀", "💗", "🐾"];
        return ["💗", "🐾", "💕"];
    }
    if (!isHalloween) {
        if (type === "gift") return ["gift", "diamond", "coin", "star"];
        if (type === "follow") return ["user", "plus", "star", "spark"];
        if (type === "share") return ["share", "spark", "star"];
        return ["like", "heart", "spark", "star"];
    }
    if (type === "follow") return ["star", "star", "star"];
    if (type === "gift") return ["candy", "candy", "pumpkin"];
    if (type === "like" || type === "tap" || type === "taps") return ["bat", "bat", "bat"];
    return ["star", "bat", "candy"];
}

function spawnParticles(type) {
    particles.innerHTML = "";
    const icons = particleSet(type);
    for (let i = 0; i < (isHalloween ? 12 : (isCatLove ? Math.min(8, {{ particle_count }}) : {{ particle_count }})); i++) {
        const p = document.createElement("span");
        p.className = "particle";
        const kind = icons[i % icons.length];
        if (isHalloween) p.innerHTML = svgParticle(kind);
        else if (isCatLove || isNavidad) p.textContent = kind;
        else p.innerHTML = svgClassicIcon(kind);
        p.style.setProperty("--x", (isHalloween ? 22 + Math.random() * 56 : 8 + Math.random() * 84) + "%");
        p.style.setProperty("--drift", ((Math.random() * 120) - 60) + "px");
        p.style.setProperty("--rise", (-(100 + Math.random() * 150)) + "px");
        p.style.setProperty("--size", (18 + Math.random() * 18) + "px");
        p.style.setProperty("--duration", ((1.8 + Math.random() * 1.5) * {{ particle_speed }}) + "s");
        p.style.setProperty("--delay", (Math.random() * .3) + "s");
        p.style.setProperty("--rot", ((Math.random() * 100) - 50) + "deg");
        if (isHalloween) {
            p.style.left = (10 + Math.random() * 80) + "%";
            p.style.top = (18 + Math.random() * 58) + "%";
            p.style.fontSize = (18 + Math.random() * 14) + "px";
        }
        particles.appendChild(p);
    }
}

function setHalloweenDecoration(type) {
    if (isHalloween || isNavidad) {
        document.body.classList.remove("event-follow", "event-like", "event-tap", "event-taps", "event-gift");
        if (type) document.body.classList.add("event-" + type);
    }
    catDeco.style.display = isHalloween && type === "follow" ? "block" : "none";
    witchDeco.style.display = isHalloween && (type === "like" || type === "tap" || type === "taps") ? "block" : "none";
    spiderDeco.style.display = isHalloween && type === "gift" ? "block" : "none";
}

function randomNavidadBaubleColor() {
    const colors = [
        { main: "#e5394f", dark: "#8f172b", glow: "rgba(229,57,79,.72)" },
        { main: "#19a86b", dark: "#075b3a", glow: "rgba(25,168,107,.72)" },
        { main: "#2788e8", dark: "#124b91", glow: "rgba(39,136,232,.72)" },
        { main: "#f2bd35", dark: "#98651b", glow: "rgba(242,189,53,.78)" },
        { main: "#a65be0", dark: "#59258a", glow: "rgba(166,91,224,.72)" },
        { main: "#f078b5", dark: "#96345f", glow: "rgba(240,120,181,.72)" },
        { main: "#20b9c4", dark: "#086b76", glow: "rgba(32,185,196,.72)" },
        { main: "#f28a32", dark: "#984514", glow: "rgba(242,138,50,.72)" }
    ];
    return colors[Math.floor(Math.random() * colors.length)];
}

function showAction(data) {
    const item = data.last_action;
    if (!item || item.id === lastActionId) return;

    const expiresAt = Number(item.expires_at || 0);
    if (expiresAt && Date.now() / 1000 >= expiresAt) return;

    lastActionId = item.id;

    if (isNavidad && item.type === "follow") {
        const ornament = randomNavidadBaubleColor();
        avatarWrap.style.setProperty("--bauble-color", ornament.main);
        avatarWrap.style.setProperty("--bauble-dark", ornament.dark);
        avatarWrap.style.setProperty("--bauble-glow", ornament.glow);
    }

    if (hideTimer) {
        clearTimeout(hideTimer);
        hideTimer = null;
    }

    const fallbackAvatar = "https://www.tiktok.com/favicon.ico";
    const esRegaloNavidad = isNavidad && item.type === "gift";
    avatar.style.display = esRegaloNavidad ? "none" : "block";
    if (!esRegaloNavidad) {
        avatar.src = item.avatar || fallbackAvatar;
        avatar.onerror = () => { avatar.onerror = null; avatar.src = fallbackAvatar; };
    }

    nameEl.textContent = item.name || "Usuario";
    if (item.type === "like" && item.total_likes != null) {
        messageEl.textContent = `${item.name || "Usuario"} lleva ${Number(item.total_likes).toLocaleString("es-ES")} likes en este Live`;
    } else {
        messageEl.textContent = item.message || "¡Gracias por apoyar el Live!";
    }
    if (isHalloween || isNavidad) badge.textContent = "";
    else if (isCatLove) badge.textContent = item.type === "follow" ? "🐾" : (item.type === "gift" ? "🎀" : "💗");
    else badge.innerHTML = svgActionBadge(item.type || "like");

    action.className = "action";
    void action.offsetWidth;
    action.className = "action show";
    setHalloweenDecoration(item.type || "like");
    spawnParticles(item.type || "like");

    const remaining = expiresAt
        ? Math.max(500, Math.min(ACTION_VISIBLE_MS, (expiresAt * 1000) - Date.now()))
        : ACTION_VISIBLE_MS;
    hideTimer = setTimeout(hideAction, remaining);
}

source.onmessage = function(e) {
    try { if (!isPreview) showAction(JSON.parse(e.data)); } catch (_) {}
};
if (isPreview) {
    const demoActions = [
        {type:"follow", name:"LunaDeCempasuchil", message:"¡Gracias por seguir el Live!", icon:"＋", avatar:"https://i.pravatar.cc/120?img=47"},
        {type:"like", name:"PatoReal", message:"¡Gracias por los taps!", icon:"♥", avatar:"https://i.pravatar.cc/120?img=12", total_likes:1280},
        {type:"gift", name:"CatrinaDorada", message:"¡Gracias por el regalo!", icon:"✦", gift_name:"Dulce de Halloween", count:3, avatar:"https://i.pravatar.cc/120?img=44"}
    ];
    let demoIndex = 0;
    const playDemo = () => {
        const sample = demoActions[demoIndex % demoActions.length];
        showAction({last_action:{...sample, id:"preview-action-" + demoIndex, expires_at:Date.now()/1000+5}});
        demoIndex++;
        setTimeout(playDemo, 5200);
    };
    playDemo();
}
</script>
</body>
</html>
"""

HTML_GOAL_WIDGET = """
<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8"><style>
html,body{
    margin:0;
    padding:0;
    background:transparent;
    color:{{ text_color }};
    font-family:'{{ font_family }}','Segoe UI',sans-serif;
    overflow:hidden;
}
.goal{
    width:min({{ width }}px,96vw);
    box-sizing:border-box;
    padding:0;
    background:transparent;
}
.goal-bar-frame{
    position:relative;
    width:100%;
    height:66px;
    padding:7px 9px;
    box-sizing:border-box;
    background:transparent;
    clip-path:polygon(1.8% 0,100% 0,98.2% 100%,0 100%);
}
.goal-bar-track{
    position:relative;
    width:100%;
    height:100%;
    box-sizing:border-box;
    background:{{ track }};
    clip-path:polygon(1.2% 0,100% 0,98.8% 100%,0 100%);
    overflow:hidden;
}
.goal-bar-fill{
    position:absolute;
    left:0;
    top:0;
    bottom:0;
    width:0;
    background:{{ fill }};
    transition:width .35s ease;
}
.goal-percent{
    position:absolute;
    inset:0;
    display:flex;
    align-items:center;
    justify-content:center;
    z-index:2;
    font-size:{{ pct_size }}px;
    line-height:1;
    font-weight:900;
    color:{{ percent_color }};
    text-shadow:0 2px 4px rgba(0,0,0,.20);
    pointer-events:none;
}
.goal-label{
    width:min(430px,58%);
    min-height:45px;
    margin-top:0;
    padding:5px 18px 7px 30px;
    box-sizing:border-box;
    display:flex;
    align-items:center;
    white-space:nowrap;
    overflow:hidden;
    text-overflow:ellipsis;
    background:transparent;
    clip-path:polygon(5% 0,100% 0,96% 100%,0 100%);
    font-size:{{ sub_size }}px;
    line-height:1.05;
    font-weight:800;
    letter-spacing:.4px;
    text-transform:uppercase;
    color:{{ fill }};
    text-shadow:0 2px 5px rgba(0,0,0,.55);
}
.goal-label-text{
    overflow:hidden;
    text-overflow:ellipsis;
    white-space:nowrap;
}
/* Meta/Goal clásico vectorial: sombras de contorno duro, como Mis Acciones. */
.goal:not(.goal-starry-halloween) .goal-percent{
    text-shadow:2px 2px 0 rgba(0,0,0,.72), 3px 3px 0 rgba(0,0,0,.24);
}
.goal:not(.goal-starry-halloween) .goal-label{
    text-shadow:2px 2px 0 rgba(0,0,0,.78), 3px 3px 0 rgba(0,0,0,.22);
}
.goal:not(.goal-starry-halloween) .goal-bar-track{
    box-shadow:2px 2px 0 rgba(0,0,0,.28);
}
.goal:not(.goal-starry-halloween) .goal-bar-fill{
    box-shadow:2px 2px 0 rgba(0,0,0,.20);
}
/* Cielo nocturno: estrellas fijas con parpadeo sutil; sin destello que recorra la barra. */
.goal.goal-starry-halloween .goal-bar-frame{height:70px;padding:6px 8px;clip-path:none}
.goal-starry-halloween .goal-bar-track{border:1px solid rgba(184,170,255,.85);border-radius:13px;background:rgba(10,9,30,.48);clip-path:none;overflow:hidden;box-shadow:0 0 0 1px rgba(88,210,255,.16),inset 0 0 16px rgba(8,10,35,.55)}
.goal-starry-halloween .goal-bar-fill{overflow:hidden;border-radius:11px;background-color:#111536;background-image:radial-gradient(circle at 12% 27%,#fff 0 1px,transparent 1.7px),radial-gradient(circle at 28% 72%,#b9eaff 0 1px,transparent 1.8px),radial-gradient(circle at 47% 35%,#fff3c4 0 1.2px,transparent 2px),radial-gradient(circle at 66% 65%,#d8caff 0 1px,transparent 1.8px),radial-gradient(circle at 83% 24%,#fff 0 1px,transparent 1.8px),radial-gradient(ellipse at 52% 110%,rgba(115,65,205,.72),transparent 58%),linear-gradient(105deg,#101632 0%,#242052 44%,#152c58 72%,#39245e 100%);box-shadow:inset 0 0 15px rgba(98,141,255,.22),0 0 12px rgba(99,105,255,.22);transition:width .55s cubic-bezier(.2,.7,.2,1)}
.goal-starry-halloween .goal-bar-fill::after{content:"✦   ·   ✧   ·   ✦";position:absolute;inset:0;display:flex;align-items:center;justify-content:flex-end;padding-right:12px;box-sizing:border-box;color:#f3f4ff;font-size:12px;letter-spacing:5px;text-shadow:0 0 7px #8bdfff,0 0 12px #b49bff;white-space:nowrap;animation:cosmicStarTwinkle 2.6s ease-in-out infinite;pointer-events:none}
.goal-starry-halloween .goal-percent{color:#f6f3ff;font-size:{{ pct_size }}px;font-weight:900;letter-spacing:.04em;font-variant-numeric:tabular-nums;text-shadow:0 2px 2px rgba(4,6,24,.95),0 0 8px rgba(142,195,255,.65)}
.goal-starry-halloween .goal-label{width:min(620px,82%);min-height:36px;margin-top:3px;padding:5px 12px;clip-path:none;font-size:{{ sub_size }}px;line-height:1.1;font-weight:800;letter-spacing:.7px;color:#d9d4ff;text-shadow:0 1px 2px rgba(6,8,28,.95),0 0 9px rgba(115,177,255,.38)}
.goal-starry-halloween.goal-complete .goal-bar-track{border-color:#d7c8ff;box-shadow:0 0 0 1px rgba(151,211,255,.3),0 0 18px rgba(130,117,255,.38),inset 0 0 16px rgba(8,10,35,.55)}
.goal-starry-halloween.goal-complete .goal-bar-fill{filter:brightness(1.22)}
@keyframes cosmicStarTwinkle{0%,100%{opacity:.68;filter:brightness(.9)}50%{opacity:1;filter:brightness(1.3)}}
@media (prefers-reduced-motion:reduce){.goal-starry-halloween *, .goal-starry-halloween *::before{animation:none!important;transition:none!important}}
/* NIEVE: barra de hielo con copos en distintas profundidades y nieve acumulada. */
.goal.goal-snow .goal-bar-frame{height:74px;padding:7px 9px;clip-path:none}
.goal-snow .goal-bar-track{
    border:1px solid rgba(211,244,255,.92);border-radius:15px;clip-path:none;overflow:hidden;
    background:linear-gradient(180deg,rgba(16,48,72,.88),rgba(35,83,111,.82) 55%,rgba(12,39,62,.94));
    box-shadow:inset 0 2px 9px rgba(3,19,34,.72),0 0 0 1px rgba(191,235,255,.22);
}
.goal-snow .goal-bar-fill{
    overflow:hidden;border-radius:13px;
    background-color:#8bc9e5;
    background-image:
      radial-gradient(ellipse at 18% 100%,rgba(255,255,255,.92) 0 2%,transparent 18%),
      radial-gradient(ellipse at 72% 108%,rgba(239,251,255,.88) 0 3%,transparent 22%),
      linear-gradient(180deg,rgba(226,248,255,.20),transparent 38%,rgba(30,103,145,.22)),
      linear-gradient(105deg,#6eb5d5 0%,#c5eafa 42%,#77bfdf 72%,#d9f3ff 100%);
    box-shadow:inset 0 2px 8px rgba(255,255,255,.55),inset 0 -5px 10px rgba(35,104,143,.34);
    transition:width .55s cubic-bezier(.2,.7,.2,1);
}
.goal-snow .goal-bar-fill::before{
    content:"";position:absolute;inset:-28px 0 0;pointer-events:none;
    background-image:
      radial-gradient(circle,rgba(255,255,255,.98) 0 1.3px,transparent 1.9px),
      radial-gradient(circle,rgba(255,255,255,.86) 0 1px,transparent 1.7px),
      radial-gradient(circle,rgba(232,249,255,.95) 0 2px,transparent 2.7px),
      radial-gradient(circle,rgba(255,255,255,.72) 0 .8px,transparent 1.5px);
    background-size:47px 43px,71px 59px,103px 77px,37px 67px;
    background-position:5px 2px,24px 17px,48px 8px,12px 31px;
    animation:snowfallInside 4.8s linear infinite;
}
.goal-snow .goal-bar-fill::after{
    content:"";position:absolute;left:-2%;right:-2%;bottom:-1px;height:14px;pointer-events:none;
    background:radial-gradient(ellipse at 8% 100%,#fff 0 43%,transparent 46%),
      radial-gradient(ellipse at 27% 105%,#f5fcff 0 48%,transparent 51%),
      radial-gradient(ellipse at 49% 105%,#fff 0 45%,transparent 48%),
      radial-gradient(ellipse at 72% 105%,#f2fbff 0 50%,transparent 53%),
      radial-gradient(ellipse at 94% 105%,#fff 0 44%,transparent 47%);
    filter:drop-shadow(0 -1px 2px rgba(255,255,255,.62));
}
.goal-snow .goal-percent{color:#fff;text-shadow:0 2px 4px rgba(10,48,72,.9),0 0 8px rgba(225,248,255,.75);font-variant-numeric:tabular-nums}
.goal-snow .goal-label{width:min(620px,82%);min-height:38px;margin-top:3px;padding:5px 12px;clip-path:none;color:#e6f8ff;text-shadow:0 2px 4px rgba(5,35,55,.9);letter-spacing:.6px}
.goal-snow .goal-paw,.goal-snow .goal-paw-trail{display:none!important}
.goal-snow.goal-complete .goal-bar-track{border-color:#fff;box-shadow:0 0 0 1px rgba(218,246,255,.35),0 0 15px rgba(164,224,250,.48),inset 0 2px 9px rgba(3,19,34,.65)}
@keyframes snowfallInside{0%{background-position:5px -28px,24px -42px,48px -65px,12px -35px}100%{background-position:18px 43px,5px 59px,71px 77px,28px 67px}}
@media (prefers-reduced-motion:reduce){.goal-snow *, .goal-snow *::before{animation:none!important;transition:none!important}}
/* Meta CatLove Magic Paws: pastel kawaii, huellas SVG y fondo totalmente transparente. */
.goal.goal-catlove .goal-bar-frame{height:70px;padding:8px 12px;clip-path:none;overflow:visible}
.goal.goal-catlove .goal-bar-track{border:2px solid rgba(255,224,242,.96);border-radius:22px;background:rgba(255,244,251,.16);clip-path:none;overflow:visible;box-shadow:0 0 0 2px rgba(225,190,248,.16),inset 0 1px 5px rgba(255,255,255,.2)}
.goal.goal-catlove .goal-bar-fill{z-index:1;border-radius:18px;background:linear-gradient(100deg,#f7a9d0 0%,#e9b8ee 48%,#c9b1f4 100%);box-shadow:inset 0 2px 4px rgba(255,255,255,.42),0 0 9px rgba(225,166,218,.22);transition:width .55s cubic-bezier(.2,.7,.2,1);will-change:width}
.goal.goal-catlove .goal-paw{display:block;position:absolute;left:0;top:50%;width:31px;height:31px;z-index:4;transform:translate(-50%,-50%);transition:left .55s cubic-bezier(.2,.7,.2,1);pointer-events:none;filter:drop-shadow(0 1px 2px rgba(113,77,145,.22));will-change:left}
.goal.goal-catlove .goal-paw svg{display:block;width:100%;height:100%;overflow:visible}
.goal.goal-catlove .goal-paw .paw-main{fill:#fffaff;stroke:#a982c9;stroke-width:1.5;stroke-linejoin:round}
.goal.goal-catlove .goal-paw .paw-pad{fill:#f6a9d0;stroke:#d887b9;stroke-width:.8}
.goal.goal-catlove .goal-paw-trail{position:absolute;inset:0;z-index:2;overflow:visible;pointer-events:none}
.goal.goal-catlove .goal-footprint{position:absolute;top:50%;width:13px;height:13px;opacity:0;transform:translate(-50%,-50%) rotate(-16deg);animation:catlovePawStamp .82s ease-out forwards}
.goal.goal-catlove .goal-footprint svg{display:block;width:100%;height:100%}
.goal.goal-catlove .goal-footprint .paw-main{fill:rgba(255,250,255,.92)}
.goal.goal-catlove .goal-footprint .paw-pad{fill:rgba(255,180,218,.95)}
.goal.goal-catlove .goal-percent{z-index:3;color:#fffaff;text-shadow:0 1px 3px rgba(111,75,139,.55);font-weight:900}
.goal.goal-catlove .goal-label{width:min(620px,82%);min-height:38px;margin-top:4px;padding:5px 12px;clip-path:none;color:#fff3fb;text-shadow:0 1px 3px rgba(111,75,139,.58);letter-spacing:.5px}
.goal.goal-catlove.goal-complete .goal-bar-track{border-color:#ffb9dc;box-shadow:0 0 0 2px rgba(255,190,225,.2),0 0 13px rgba(220,165,231,.3)}
@keyframes catlovePawStamp{0%{opacity:0;transform:translate(-50%,-50%) scale(.45) rotate(-25deg)}28%{opacity:.78;transform:translate(-50%,-50%) scale(1.12) rotate(-10deg)}100%{opacity:0;transform:translate(-50%,-50%) scale(.82) rotate(5deg)}}
@media (prefers-reduced-motion:reduce){.goal-catlove *, .goal-catlove *::before{animation:none!important;transition:none!important}}
</style></head><body><div class="goal {{ 'goal-starry-halloween' if design == 'goal_starry_halloween' else ('goal-snow' if design == 'goal_snow' else ('goal-catlove' if design == 'catlove' else '')) }}">
    <div class="goal-bar-frame">
        <div class="goal-bar-track">
            <div class="goal-bar-fill" id="fill"></div>
            <div class="goal-paw-trail" id="pawTrail" aria-hidden="true"></div>
            <div class="goal-paw" id="goalPaw" aria-hidden="true">
                <svg viewBox="0 0 48 48">
                    <g class="paw-main">
                        <ellipse cx="9.5" cy="16" rx="5.1" ry="6.7" transform="rotate(-24 9.5 16)"/>
                        <ellipse cx="20" cy="9.5" rx="4.8" ry="6.7" transform="rotate(-8 20 9.5)"/>
                        <ellipse cx="30" cy="9.5" rx="4.8" ry="6.7" transform="rotate(8 30 9.5)"/>
                        <ellipse cx="38.5" cy="16" rx="5.1" ry="6.7" transform="rotate(24 38.5 16)"/>
                        <path d="M24 20 C18.5 16.8 12.5 20.2 12.5 27 C12.5 33 18 37.2 21.2 39 C22.5 39.7 23.2 41 24 42 C24.8 41 25.5 39.7 26.8 39 C30 37.2 35.5 33 35.5 27 C35.5 20.2 29.5 16.8 24 20Z"/>
                    </g>
                    <g class="paw-pad">
                        <ellipse cx="9.5" cy="16" rx="2.2" ry="3.2" transform="rotate(-24 9.5 16)"/>
                        <ellipse cx="20" cy="9.5" rx="2" ry="3.1" transform="rotate(-8 20 9.5)"/>
                        <ellipse cx="30" cy="9.5" rx="2" ry="3.1" transform="rotate(8 30 9.5)"/>
                        <ellipse cx="38.5" cy="16" rx="2.2" ry="3.2" transform="rotate(24 38.5 16)"/>
                        <path d="M24 23 C20.5 20.8 16.3 23 16.3 27.3 C16.3 31.1 20.4 34.4 24 36.8 C27.6 34.4 31.7 31.1 31.7 27.3 C31.7 23 27.5 20.8 24 23Z"/>
                    </g>
                </svg>
            </div>
            <div class="goal-percent" id="pct">0%</div>
        </div>
    </div>
    <div class="goal-label"><div class="goal-label-text" id="label">META - 0 / {{ target }} FOLLOWS</div></div>
</div>
<script>
const isPreview = new URLSearchParams(location.search).get('preview') === '1';
const es=isPreview ? {onmessage:null} : new EventSource('/stream');
const goalType='{{ goal_type }}';
const target={{ target }};
const fillEl=document.getElementById('fill');
const pctEl=document.getElementById('pct');
const labelEl=document.getElementById('label');
const goalPawEl=document.getElementById('goalPaw');
const pawTrailEl=document.getElementById('pawTrail');
let previousGoalPct=null;
const pawPrintSvg=`<svg viewBox="0 0 48 48" aria-hidden="true">
    <g class="paw-main">
        <ellipse cx="9.5" cy="16" rx="5.1" ry="6.7" transform="rotate(-24 9.5 16)"/>
        <ellipse cx="20" cy="9.5" rx="4.8" ry="6.7" transform="rotate(-8 20 9.5)"/>
        <ellipse cx="30" cy="9.5" rx="4.8" ry="6.7" transform="rotate(8 30 9.5)"/>
        <ellipse cx="38.5" cy="16" rx="5.1" ry="6.7" transform="rotate(24 38.5 16)"/>
        <path d="M24 20 C18.5 16.8 12.5 20.2 12.5 27 C12.5 33 18 37.2 21.2 39 C22.5 39.7 23.2 41 24 42 C24.8 41 25.5 39.7 26.8 39 C30 37.2 35.5 33 35.5 27 C35.5 20.2 29.5 16.8 24 20Z"/>
    </g>
    <g class="paw-pad">
        <ellipse cx="9.5" cy="16" rx="2.2" ry="3.2" transform="rotate(-24 9.5 16)"/>
        <ellipse cx="20" cy="9.5" rx="2" ry="3.1" transform="rotate(-8 20 9.5)"/>
        <ellipse cx="30" cy="9.5" rx="2" ry="3.1" transform="rotate(8 30 9.5)"/>
        <ellipse cx="38.5" cy="16" rx="2.2" ry="3.2" transform="rotate(24 38.5 16)"/>
        <path d="M24 23 C20.5 20.8 16.3 23 16.3 27.3 C16.3 31.1 20.4 34.4 24 36.8 C27.6 34.4 31.7 31.1 31.7 27.3 C31.7 23 27.5 20.8 24 23Z"/>
    </g>
</svg>`;

function spawnPawTrail(fromPct,toPct){
    if(!pawTrailEl || toPct<=fromPct) return;
    const delta=toPct-fromPct;
    const count=delta>=12 ? 2 : 1;
    for(let i=0;i<count;i++){
        const stamp=document.createElement('span');
        stamp.className='goal-footprint';
        const position=count===1 ? Math.max(1,toPct-2.5) : fromPct+delta*((i+1)/(count+1));
        stamp.style.left=position+'%';
        stamp.innerHTML=pawPrintSvg;
        pawTrailEl.appendChild(stamp);
        window.setTimeout(()=>stamp.remove(),900);
    }
}

function update(d){
    let value=0,targetLocal=target,label='META',unit='FOLLOWS';

    if(goalType==='likes'){
        value=d.total_likes||0;
        unit='LIKES';
    }else if(goalType==='likes_persona'){
        const x=d.last_like_goal||{};
        value=x.progress||0;
        targetLocal=x.target||target;
        label=x.name ? 'META - @'+x.name : 'META';
        unit='LIKES';
    }else{
        value=d.follows_total||0;
        unit='FOLLOWS';
    }

    const t=Math.max(1,targetLocal);
    const shown=Math.min(value,t);
    const pct=Math.round(shown/t*100);

    fillEl.style.width=pct+'%';
    if(goalPawEl) goalPawEl.style.left=pct+'%';
    if(previousGoalPct!==null && pct>previousGoalPct) spawnPawTrail(previousGoalPct,pct);
    previousGoalPct=pct;
    pctEl.textContent=pct+'%';
    document.querySelector('.goal').classList.toggle('goal-complete', pct >= 100);

    if(goalType==='likes_persona' && label!=='META'){
        labelEl.textContent=label+' - '+shown+' / '+t+' '+unit;
    }else{
        labelEl.textContent='META - '+shown+' / '+t+' '+unit;
    }
}

es.onmessage=e=>{
    try{update(JSON.parse(e.data))}catch(_){}
};
if(isPreview){
    const demoTarget=Math.max(1,Number(target)||1);
    const firstValue=Math.min(demoTarget,Math.max(0,Math.round(demoTarget*.62)));
    const nextValue=Math.min(demoTarget,Math.max(firstValue+1,Math.round(demoTarget*.70)));
    const demoStart={follows_total:firstValue,total_likes:firstValue,last_like_goal:{name:'FlorDeLuna',progress:firstValue,target:demoTarget}};
    const demoNext={follows_total:nextValue,total_likes:nextValue,last_like_goal:{name:'FlorDeLuna',progress:nextValue,target:demoTarget}};
    es.onmessage({data:JSON.stringify(demoStart)});
    window.setTimeout(()=>es.onmessage({data:JSON.stringify(demoNext)}),720);
}
</script></body></html>
"""



HTML_TIMER_WIDGET = """
<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}
body{font-family:'{{ font }}','Segoe UI',sans-serif;color:{{ text }}}
.wrap{position:relative;display:flex;align-items:center;justify-content:center;width:100%;height:100%;padding:18px;isolation:isolate}
.timer{position:relative;z-index:2;font-variant-numeric:tabular-nums;letter-spacing:.12em;font-size:{{ size }}px;font-weight:800;line-height:1;padding:.2em .32em;border-radius:{{ radius }}px;background:{{ bg }};border:{{ border_width }}px solid {{ border }};text-shadow:0 2px 5px rgba(0,0,0,.35);white-space:nowrap;transition:color .25s,border-color .25s,background .25s}
.timer.zero{color:{{ expired }}}
.theme-neon .timer{color:#73fbd3;background:rgba(8,15,30,.78);border:1px solid #73fbd3;border-radius:12px;text-shadow:0 0 7px #00ffc8,0 0 18px #00ffc8;box-shadow:0 0 8px rgba(0,255,200,.65),inset 0 0 12px rgba(0,255,200,.12)}
.theme-cosmic .timer{color:#d9ccff;background:linear-gradient(135deg,rgba(13,10,38,.9),rgba(37,19,69,.76));border:1px solid #9b8cff;border-radius:16px;text-shadow:0 0 8px #9b8cff,0 0 20px #694cff;box-shadow:0 0 16px rgba(126,91,255,.42)}
.theme-cosmic .timer:before{content:"✦  ·  ✧  ·  ";color:#b8a8ff;font-size:.42em;vertical-align:middle}.theme-cosmic .timer:after{content:"  ·  ✧  ·  ✦";color:#b8a8ff;font-size:.42em;vertical-align:middle}
/* Halloween vectorial compacto: sustito tierno, sin agrandar la barra. */
.halloween-icon{display:none;flex:0 0 auto;width:25px;height:29px;overflow:visible;filter:drop-shadow(0 0 4px rgba(255,125,180,.45))}
.theme-dia_muertos .wrap{padding:4px;gap:5px}
.theme-dia_muertos .halloween-icon{display:block}
.theme-dia_muertos .ghost-icon{animation:ghostBob 2.6s ease-in-out infinite;transform-origin:center}
.theme-dia_muertos .bat-icon{animation:batFlutter 1.8s ease-in-out infinite;transform-origin:center}
.theme-dia_muertos .timer{color:#ffe6a8;background:linear-gradient(135deg,rgba(22,13,37,.9),rgba(43,14,43,.86));border:1px solid #f0a64b;border-radius:12px;letter-spacing:.1em;text-shadow:0 0 6px rgba(255,181,65,.78),0 0 13px rgba(255,83,153,.36);box-shadow:0 0 8px rgba(255,151,57,.3),inset 0 0 9px rgba(255,83,153,.1);padding:.2em .34em;animation:calacaGlow 3.2s ease-in-out infinite}
.theme-dia_muertos .timer:before,.theme-dia_muertos .timer:after{content:none}
.theme-dia_muertos .timer.zero{color:{{ expired }}}
.theme-minimal .timer{color:#fff;background:transparent;border:0;border-radius:0;text-shadow:0 2px 5px rgba(0,0,0,.7);letter-spacing:.08em;padding:.08em .12em}.theme-minimal .timer.zero{color:{{ expired }}}
@keyframes calacaGlow{0%,100%{transform:translateY(0);box-shadow:0 0 7px rgba(255,166,63,.28),inset 0 0 7px rgba(244,91,133,.08)}50%{transform:translateY(-1px);box-shadow:0 0 13px rgba(255,166,63,.48),0 0 18px rgba(244,91,133,.2),inset 0 0 10px rgba(244,91,133,.14)}}
@keyframes ghostBob{0%,100%{transform:translateY(1px) rotate(-4deg)}50%{transform:translateY(-3px) rotate(4deg)}}
@keyframes batFlutter{0%,100%{transform:translateY(0) rotate(-3deg) scale(1)}50%{transform:translateY(-2px) rotate(3deg) scale(1.06)}}
@media(prefers-reduced-motion:reduce){.theme-dia_muertos *, .theme-dia_muertos *:before,.theme-dia_muertos *:after{animation:none!important;transition:none!important}}
/* CatLove: gatitos, huellitas y ovillo; fondo transparente y animaciones ligeras. */
.theme-catlove .wrap{gap:9px;padding:14px 22px;}
.theme-catlove .timer{color:#fff8ff;background:linear-gradient(145deg,rgba(48,30,78,.96),rgba(103,75,151,.94) 62%,rgba(132,91,166,.92));border:2px solid #f0e4ff;border-radius:20px;letter-spacing:.09em;padding:.25em .38em;text-shadow:0 2px 0 #493263,0 0 10px rgba(232,214,255,.5);box-shadow:0 0 0 3px rgba(164,139,211,.2),0 0 18px rgba(174,145,226,.38),inset 0 1px 0 rgba(255,255,255,.34);}
.theme-catlove .timer:before,.theme-catlove .timer:after{content:none}
.catlove-cat{display:none;flex:0 0 auto;width:40px;height:42px;overflow:visible;filter:drop-shadow(0 2px 3px rgba(38,19,61,.4));}
.theme-catlove .catlove-cat{display:block;animation:catLoveFloat 3s ease-in-out infinite;}
.theme-catlove .catlove-cat.right{animation-delay:-1.5s;}
.theme-catlove .timer.zero{color:#ffb6d8;text-shadow:0 0 9px rgba(255,139,194,.7);}
.catlove-paw{display:none;position:absolute;width:19px;height:19px;z-index:1;opacity:.88;filter:drop-shadow(0 1px 2px rgba(55,25,83,.28));pointer-events:none;}
.theme-catlove .catlove-paw{display:block;}
.theme-catlove .paw-one{left:8%;top:12%;animation:pawDrift 4.8s ease-in-out infinite;}
.theme-catlove .paw-two{right:8%;bottom:12%;animation:pawDrift 5.4s ease-in-out -2s infinite;}
.theme-catlove .paw-three{left:19%;bottom:9%;width:14px;height:14px;opacity:.65;animation:pawDrift 5s ease-in-out -1s infinite;}
.catlove-yarn{display:none;position:absolute;right:4%;top:7%;width:25px;height:25px;z-index:1;filter:drop-shadow(0 1px 2px rgba(55,25,83,.3));pointer-events:none;}
.theme-catlove .catlove-yarn{display:block;animation:yarnBounce 3.6s ease-in-out infinite;}
@keyframes catLoveFloat{0%,100%{transform:translateY(1px) rotate(-3deg)}50%{transform:translateY(-4px) rotate(3deg)}}
@keyframes pawDrift{0%,100%{transform:translateY(2px) rotate(-8deg);opacity:.58}50%{transform:translateY(-5px) rotate(8deg);opacity:1}}
@keyframes yarnBounce{0%,100%{transform:translateY(0) rotate(-8deg)}50%{transform:translateY(-4px) rotate(12deg)}}
@media(prefers-reduced-motion:reduce){.theme-catlove *, .theme-catlove *:before,.theme-catlove *:after{animation:none!important;transition:none!important}}
</style></head><body class="theme-{{ design }}"><div class="wrap"><svg class="catlove-paw paw-one" viewBox="0 0 24 24" aria-hidden="true"><g fill="#e8d7ff" stroke="#a879d1" stroke-width=".8"><ellipse cx="12" cy="15.5" rx="6" ry="4.8"/><ellipse cx="5.5" cy="9" rx="2.4" ry="3.2"/><ellipse cx="10" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="15" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="19" cy="9" rx="2.4" ry="3.2"/></g></svg><svg class="catlove-paw paw-two" viewBox="0 0 24 24" aria-hidden="true"><g fill="#f5b9da" stroke="#bd78a7" stroke-width=".8"><ellipse cx="12" cy="15.5" rx="6" ry="4.8"/><ellipse cx="5.5" cy="9" rx="2.4" ry="3.2"/><ellipse cx="10" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="15" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="19" cy="9" rx="2.4" ry="3.2"/></g></svg><svg class="catlove-paw paw-three" viewBox="0 0 24 24" aria-hidden="true"><g fill="#d7c1f4"><ellipse cx="12" cy="15.5" rx="6" ry="4.8"/><ellipse cx="5.5" cy="9" rx="2.4" ry="3.2"/><ellipse cx="10" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="15" cy="5.8" rx="2.4" ry="3.2"/><ellipse cx="19" cy="9" rx="2.4" ry="3.2"/></g></svg><svg class="catlove-yarn" viewBox="0 0 32 32" aria-hidden="true"><circle cx="15" cy="16" r="11" fill="#f2b1d5" stroke="#fff0fa" stroke-width="1.4"/><path d="M7 11q8 1 15 11M8 20q7-10 16-9M11 6q-1 10 12 20M4 16q12-5 22 1" fill="none" stroke="#b36fae" stroke-width="1.7" stroke-linecap="round"/><path d="M23 24q5 2 6 6" fill="none" stroke="#f3b7d8" stroke-width="1.8" stroke-linecap="round"/></svg><svg class="catlove-cat left" viewBox="0 0 44 44" aria-hidden="true"><path d="M7 17 6 3l12 8q4-1 8 0L38 3l-1 14q4 5 2 12-4 11-17 11T5 29q-2-7 2-12Z" fill="#b99be8" stroke="#f0ddff" stroke-width="1.8" stroke-linejoin="round"/><path d="m10 8 7 5-7 1Z M34 8l-7 5 7 1Z" fill="#f5a4ce"/><ellipse cx="16" cy="23" rx="2" ry="3" fill="#39204f"/><ellipse cx="28" cy="23" rx="2" ry="3" fill="#39204f"/><path d="m20 28 2 2 2-2Z" fill="#f5a4ce"/><path d="M22 30q-3 4-6 1m6-1q3 4 6 1M12 28l-6-1m6 4-6 1m26-4 6-1m-6 4 6 1" fill="none" stroke="#704b91" stroke-width="1.2" stroke-linecap="round"/></svg><svg class="halloween-icon ghost-icon" viewBox="0 0 32 36" aria-hidden="true"><path d="M5 31V16C5 8.8 9.9 3.5 16 3.5S27 8.8 27 16v15l-5-3.5-5 3.5-5-3.5Z" fill="#eee8ff" stroke="#c5a8ff" stroke-width="1.5" stroke-linejoin="round"/><ellipse cx="12" cy="16" rx="1.8" ry="2.8" fill="#352044"/><ellipse cx="21" cy="16" rx="1.8" ry="2.8" fill="#352044"/><path d="M13 22q3 3 6 0" fill="none" stroke="#ff659b" stroke-width="1.7" stroke-linecap="round"/><circle cx="8.5" cy="21" r="2" fill="#ff9cb7" opacity=".8"/><circle cx="24" cy="21" r="2" fill="#ff9cb7" opacity=".8"/><path d="M4 8l2-2m19 1 3-2" stroke="#ffc45b" stroke-width="1.4" stroke-linecap="round"/></svg><div id="timer" class="timer">10:00</div><svg class="halloween-icon bat-icon" viewBox="0 0 34 36" aria-hidden="true"><path d="M17 13 13 5 10 13 2 9 4 20 10 25 14 21 17 26 20 21 24 25 30 20 32 9 24 13 21 5Z" fill="#a98bff" stroke="#d3c1ff" stroke-width="1.4" stroke-linejoin="round"/><path d="M13 16l-1 3m9-3 1 3" stroke="#20152f" stroke-width="2" stroke-linecap="round"/><path d="M15 21l2 2 2-2" fill="#ff8db4"/><path d="M6 29l1.5 2.5L10 33l-2.5 1.5L6 37l-1.5-2.5L2 33l2.5-1.5Z" fill="#ffbd58" transform="translate(1 -4) scale(.8)"/><circle cx="28" cy="29" r="2" fill="#ffbd58"/></svg><svg class="catlove-cat right" viewBox="0 0 44 44" aria-hidden="true"><path d="M7 17 6 3l12 8q4-1 8 0L38 3l-1 14q4 5 2 12-4 11-17 11T5 29q-2-7 2-12Z" fill="#a982d5" stroke="#f0ddff" stroke-width="1.8" stroke-linejoin="round"/><path d="m10 8 7 5-7 1Z M34 8l-7 5 7 1Z" fill="#ffb8d9"/><ellipse cx="16" cy="23" rx="2" ry="3" fill="#39204f"/><ellipse cx="28" cy="23" rx="2" ry="3" fill="#39204f"/><path d="m20 28 2 2 2-2Z" fill="#ffb8d9"/><path d="M22 30q-3 4-6 1m6-1q3 4 6 1m-16-2-6-1m6 4-6 1m26-4 6-1m-6 4 6 1" fill="none" stroke="#704b91" stroke-width="1.2" stroke-linecap="round"/></svg></div>
<script>
const el=document.getElementById('timer');
const preview={{ 'true' if preview else 'false' }};
let demoRemaining=10*60;
function paint(n){n=Math.max(0,Math.ceil(n));let h=Math.floor(n/3600),m=Math.floor((n%3600)/60),s=n%60;el.textContent=(h>0?String(h).padStart(2,'0')+':':'')+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');el.classList.toggle('zero',n===0)}
function render(){if(preview){paint(demoRemaining);demoRemaining=Math.max(0,demoRemaining-1);if(demoRemaining===0)demoRemaining=10*60;return;}fetch('/timer/state',{cache:'no-store'}).then(r=>r.json()).then(d=>paint(d.remaining)).catch(()=>{});}
render();setInterval(render,1000);
</script></body></html>
"""

@app.route("/widget/timer")
def widget_timer():
    def qint(name, default, low=1, high=300):
        try: return max(low, min(high, int(request.args.get(name, default))))
        except (TypeError, ValueError): return default
    design = request.args.get("design", "classic").strip().lower()
    if design not in {"classic", "neon", "cosmic", "dia_muertos", "minimal", "catlove"}:
        design = "classic"
    return render_template_string(HTML_TIMER_WIDGET,
        design=design,
        preview=request.args.get("preview", "0") == "1",
        font=request.args.get("font", "Segoe UI"), text=request.args.get("text", "#ffffff"),
        bg=request.args.get("bg", "rgba(25,25,30,.82)"), border=request.args.get("border", "rgba(255,255,255,.18)"),
        border_width=qint("border_width", 1, 0, 10), radius=qint("radius", 18, 0, 100),
        size=qint("size", 54, 12, 240), expired=request.args.get("expired", "#ff6b6b"))

@app.route("/timer/state")
def timer_state():
    return {"remaining": timer_remaining(), "running": TIMER_RUNNING}

@app.route("/widget/myactions")
def widget_myactions():
    def qint(name, default, low=None, high=None):
        try:
            value = int(request.args.get(name, default))
        except (TypeError, ValueError):
            value = default
        if low is not None:
            value = max(low, value)
        if high is not None:
            value = min(high, value)
        return value

    def qfloat(name, default, low, high):
        try:
            value = float(request.args.get(name, default))
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    return render_template_string(
        HTML_MY_ACTIONS_WIDGET,
        font_family=request.args.get("font", "Segoe UI"),
        design=request.args.get("design", "myactions"),
        text_color=request.args.get("text", "#ffffff"),
        accent_color=request.args.get("accent", "#38d9c5"),
        shadow_color=request.args.get("shadow", "rgba(0,0,0,.85)"),
        action_bg=request.args.get("action_bg", "transparent"),
        card_width=qint("width", 380),
        avatar_size=qint("avatar_size", 100),
        name_size=qint("name_size", 42),
        message_size=qint("message_size", 24),
        shadow_blur=qint("shadow_blur", 10, 0, 40),
        glow_intensity=qint("glow", 12, 0, 60),
        avatar_border=request.args.get("avatar_border", request.args.get("accent", "#38d9c5")),
        avatar_border_width=qint("avatar_border_width", 3, 0, 12),
        avatar_radius=qint("avatar_radius", 50, 0, 50),
        frame_color=request.args.get("frame_color", request.args.get("accent", "#38d9c5")),
        secondary_frame_color=request.args.get("secondary_frame_color", "rgba(220,190,120,.8)"),
        frame_width=qint("frame_width", 2, 0, 12),
        badge_border=request.args.get("badge_border", request.args.get("accent", "#38d9c5")),
        icon_size=qint("icon_size", 30, 14, 72),
        particle_count=qint("particle_count", 14, 0, 40),
        particle_speed=qfloat("particle_speed", 1.0, 0.25, 3.0),
        action_duration=qint("action_duration", 5000, 1000, 20000)
    )

@app.route("/widget/goal")
def widget_goal():
    def qi(name, default):
        try: return max(1, int(request.args.get(name, default)))
        except (TypeError, ValueError): return default
    return render_template_string(HTML_GOAL_WIDGET,
        font_family=request.args.get("font", "Segoe UI"), text_color=request.args.get("text", "#ffffff"),
        accent=request.args.get("accent", "#7b3f91"), bg=request.args.get("bg", "transparent"),
        border=request.args.get("border", "transparent"), shadow=request.args.get("shadow", "transparent"),
        track=request.args.get("track", "#55b4d6"), fill=request.args.get("fill", "#55b4d6"),
        frame_color=request.args.get("frame", "transparent"), label_bg=request.args.get("label_bg", "transparent"), percent_color=request.args.get("percent", "#238f8b"),
        width=qi("goal_width", qi("width", 1460)), title_size=qi("title_size", 20), count_size=qi("count_size", 24), pct_size=qi("pct_size", 30), sub_size=qi("sub_size", 22), glow=qi("glow", 0),
        title=request.args.get("title", "New Followers"), target=qi("target", config.get("meta_follows",100)), goal_type=request.args.get("goal", "follows"), design=request.args.get("design", "goal"))

def render_custom_widget(widget_type, default_title):
    preview = request.args.get("preview", "0") == "1"
    if preview and widget_type == "topdonator" and request.args.get("design") == "standard":
        pass
    bg_color = request.args.get("bg", "rgba(30, 30, 46, 0.9)")
    card_bg = request.args.get("card_bg", "rgba(0, 0, 0, 0.4)")
    text_color = request.args.get("text", "#cdd6f4")
    accent_color = request.args.get("accent", "#89b4fa")
    border_color = request.args.get("border", "rgba(49, 50, 68, 0.8)")
    shadow_color = request.args.get("shadow", "rgba(0, 0, 0, 0.8)")
    font_family = request.args.get("font", "Segoe UI")
    title = request.args.get("title", default_title)
    design = request.args.get("design", "standard")
    
    try: max_users = int(request.args.get("max", 5))
    except ValueError: max_users = 5

    try: font_size = int(request.args.get("font_size", 14))
    except ValueError: font_size = 14

    try: title_font_size = int(request.args.get("title_font_size", 16))
    except ValueError: title_font_size = 16

    try: avatar_size = int(request.args.get("avatar_size", 52))
    except ValueError: avatar_size = 52

    try: gap_size = int(request.args.get("gap", 12))
    except ValueError: gap_size = 12

    try: padding_size = int(request.args.get("padding", 8))
    except ValueError: padding_size = 8

    try: card_width = int(request.args.get("width", 340))
    except ValueError: card_width = 340

    try: shadow_blur = int(request.args.get("shadow_blur", 10))
    except ValueError: shadow_blur = 10

    try: glow_intensity = int(request.args.get("glow", 8))
    except ValueError: glow_intensity = 8

    # Controles avanzados exclusivos del Top Likes
    def qint(name, default):
        try: return int(request.args.get(name, default))
        except (TypeError, ValueError): return default
    card_radius = qint("radius", 50)
    card_blur = qint("card_blur", 4)
    card_border_width = qint("border_width", 0)
    avatar_radius = max(0, min(50, qint("avatar_radius", 50)))
    heart_size = qint("heart_size", max(12, font_size))
    crown_size = qint("crown_size", 16)
    crown_top = qint("crown_top", -14)
    crown_display = "block" if request.args.get("crown", "1") == "1" else "none"
    heart_animation = "heartPop" if request.args.get("heart_anim", "heartbeat") == "pop" else "heartbeat"
    rank_display = "block" if request.args.get("show_rank", "0") == "1" else "none"
    badge_display = "block" if request.args.get("show_badges", "0") == "1" else "none"
    rank_color = request.args.get("rank_color", accent_color)
    top1_bg = request.args.get("top1_bg", card_bg)

    return render_template_string(
        HTML_BASE_WIDGET,
        widget_type=widget_type,
        preview=preview,
        title=title,
        bg_color=bg_color,
        card_bg=card_bg,
        text_color=text_color,
        accent_color=accent_color,
        border_color=border_color,
        shadow_color=shadow_color,
        font_family=font_family,
        design=design,
        max_users=max_users,
        font_size=font_size,
        title_font_size=title_font_size,
        avatar_size=avatar_size,
        gap_size=gap_size,
        padding_size=padding_size,
        card_width=card_width,
        shadow_blur=shadow_blur,
        glow_intensity=glow_intensity,
        card_radius=card_radius,
        card_blur=card_blur,
        card_border_width=card_border_width,
        avatar_radius=avatar_radius,
        heart_size=heart_size,
        heart_animation=heart_animation,
        crown_size=crown_size,
        crown_top=crown_top,
        crown_display=crown_display,
        rank_display=rank_display,
        badge_display=badge_display,
        rank_color=rank_color,
        top1_bg=top1_bg
    )

@app.route("/widget/topliker")
def widget_topliker():
    return render_custom_widget("topliker", "")
@app.route("/widget/topdonator")
def widget_topdonator():
    return render_custom_widget("topdonator", "Top Donadores")
@app.route("/widget/lastfollower")
def widget_lastfollower():
    return render_custom_widget("lastfollower", "Último Seguidor")

@app.route("/stream")
def stream():
    def event_stream():
        q = queue.Queue()
        overlay_subscribers.append(q)
        try:
            broadcast_overlay_data()
            while True:
                data = q.get()
                yield f"data: {json.dumps(data)}\n\n"
        except GeneratorExit:
            overlay_subscribers.remove(q)

    return Response(event_stream(), mimetype="text/event-stream")

def obtener_avatar_usuario(user):
    """Obtiene la URL de la foto de perfil desde distintos modelos/versiones de TikTokLive."""
    if user is None:
        return ""

    # Atributos directos que algunas versiones exponen.
    for attr in (
        "avatar_url", "avatar_thumb_url", "avatar_medium_url",
        "avatar_larger_url", "profile_picture_url", "profile_pic_url"
    ):
        try:
            value = getattr(user, attr, None)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value
        except Exception:
            pass

    # Objetos de imagen de TikTokLive suelen contener url_list.
    for attr in ("avatar_thumb", "avatar_medium", "avatar_larger", "avatar"):
        try:
            obj = getattr(user, attr, None)
            if obj is None:
                continue

            urls = getattr(obj, "url_list", None)
            if urls:
                if isinstance(urls, (list, tuple)):
                    for url in urls:
                        if isinstance(url, str) and url.startswith(("http://", "https://")):
                            return url
                elif isinstance(urls, str) and urls.startswith(("http://", "https://")):
                    return urls

            # Por si la biblioteca devuelve directamente una URL.
            if isinstance(obj, str) and obj.startswith(("http://", "https://")):
                return obj
        except Exception:
            pass

    # Último intento: revisar diccionarios/objetos internos comunes.
    try:
        data = getattr(user, "__dict__", {}) or {}
        for key in ("avatar_url", "avatar_thumb_url", "avatar_medium_url",
                    "avatar_larger_url", "profile_picture_url", "profile_pic_url"):
            value = data.get(key)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value
        for key in ("avatar_thumb", "avatar_medium", "avatar_larger", "avatar"):
            obj = data.get(key)
            if isinstance(obj, dict):
                urls = obj.get("url_list") or obj.get("urlList")
                if isinstance(urls, (list, tuple)):
                    for url in urls:
                        if isinstance(url, str) and url.startswith(("http://", "https://")):
                            return url
    except Exception:
        pass

    return ""


def obtener_nombre_usuario(user):
    """Devuelve el nombre visible de TikTok (nickname), no el @username/unique_id."""
    if user is None:
        return 'Usuario'
    username = str(getattr(user, 'unique_id', getattr(user, 'unique_id_str', '')) or '').lower()
    nickname = str(getattr(user, 'nickname', '') or '').strip()
    nombre = extraer_o_limpiar_emojis(nickname, max_emojis=1) if nickname else ''
    nombre = nombre.strip() if nombre else ''
    if username and nombre:
        NOMBRES_POR_USUARIO[username] = nombre
    return nombre or 'Usuario'

def broadcast_overlay_data():
    global ULTIMA_ACCION
    top_likers = sorted(LIKES_POR_USUARIO.items(), key=lambda x: x[1], reverse=True)[:15]
    formatted_likers = [
        {"name": NOMBRES_POR_USUARIO.get(k, k), "score": v, "progress": v, "goal_hits": 0,
         "goal_active": True, "avatar": AVATARES_POR_USUARIO.get(k, "")}
        for k, v in top_likers
    ]
    top_donators = sorted(DONACIONES_POR_USUARIO.items(), key=lambda x: x[1], reverse=True)[:15]
    formatted_donators = [
        {"name": NOMBRES_POR_USUARIO.get(k, k), "score": v, "progress": v, "goal_hits": 0,
         "goal_active": True, "avatar": AVATARES_POR_USUARIO.get(k, "")}
        for k, v in top_donators
    ]

    active_action = ULTIMA_ACCION
    if active_action:
        expires_at = float(active_action.get("expires_at", 0) or 0)
        if expires_at and time.time() >= expires_at:
            active_action = None
            ULTIMA_ACCION = None

    payload = {
        "toplikers": formatted_likers,
        "topdonators": formatted_donators,
        "last_gift": ULTIMO_REGALO,
        "last_follower": ULTIMO_SEGUIDOR,
        "last_action": active_action,
        "total_likes": STATS["likes_totales"],
        "follows_total": STATS["follows"],
        "last_like_goal": dict(ULTIMO_LIKE_META or {})
    }
    for q in list(overlay_subscribers):
        try:
            q.put(payload)
        except Exception:
            pass

def run_flask_server():
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

CONFIG_FILE = 'config.json'
CONFIG_DEFAULTS = {
    'usuario': '@', 'volumen': 0.6, 'volumen_alertas': 0.7, 'volumen_musica': 0.2,
    'voz': 'es-MX-JorgeNeural', 'motor_tts': 'Edge TTS', 'idioma_gtts': 'es', 'velocidad': '+30%', 'tono': '+0Hz',
    'limite_caracteres': 100, 'palabras_censuradas': 'groseria1, groseria2',
    'reemplazos': 'gg:yiyi, xq:porque, q:que, k:que, 67:six seven, tbm:también',
    'restringir_subs': False, 'nivel_sub_minimo': 2, 'restringir_mods': False,
    'restringir_lista': False, 'lista_blanca': 'usuario, usuario', 'lista_djs': '',
    'no_leer_usuario': False, 'no_leer_respuestas': False,
    'alerta_regalos': True, 'alerta_follows': True, 'alerta_likes_general': False,
    'meta_likes_general': 1000, 'repetir_likes_general': True,
    'alerta_likes_persona': True, 'meta_likes_persona': 50, 'repetir_likes_persona': True,
    'url_regalo': '', 'url_follow': '', 'url_like_general': '', 'url_like_persona': '',
    'alertas_regalos_personalizadas': [],  # Alertas independientes por regalo
    'alertas_emotes_personalizadas': [],   # Alertas independientes por emote
    'agradecer_regalos': True,

    'fuente_interfaz': 'Segoe UI',
    'timer_settings': {'start_minutes': 10, 'coin_seconds': 1, 'gift_seconds': 30, 'follow_seconds': 60, 'like_seconds': 0.001, 'gift_coin_ranges': [{'min_coins': 5, 'max_coins': 10, 'seconds': 30, 'enabled': True}], 'coin_enabled': True, 'follow_enabled': True, 'like_enabled': True},
    'widget_designs': {
        'topliker': {'design': 'toplikes_custom', 'max': 5, 'title': ''},
        'topdonator': {'design': 'toplikes_custom', 'max': 5, 'title': 'Top Donadores'},
        'myactions': {'design': 'myactions', 'max': 1, 'title': 'Mis Acciones'},
        'lastfollower': {'design': 'standard', 'max': 1, 'title': 'Último Seguidor'},
        'goal': {'design': 'goal', 'max': 1, 'title': 'Meta de Follows'},
    },
}

def cargar_configuracion():
    # irreducible cflow, using cdg fallback
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                datos = json.load(f)
                return {**CONFIG_DEFAULTS, **datos}
        except Exception:
            return CONFIG_DEFAULTS
    else:
        return CONFIG_DEFAULTS
    return CONFIG_DEFAULTS
def guardar_configuracion(datos):
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(datos, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f'Error al guardar config: {e}')
config = cargar_configuracion()
TIMER_SETTINGS.update(config.get('timer_settings', {}) or {})
TIMER_SETTINGS.pop('share_seconds', None)  # Opción retirada del temporizador.
TIMER_SETTINGS.pop('comment_seconds', None)  # Opción retirada del temporizador.
TIMER_SETTINGS.setdefault('gift_coin_ranges', [{'min_coins': 5, 'max_coins': 10, 'seconds': 30}])
for _timer_key in ('coin_enabled', 'follow_enabled', 'like_enabled'):
    TIMER_SETTINGS.setdefault(_timer_key, True)
for _gift_rule in TIMER_SETTINGS.get('gift_coin_ranges', []):
    if isinstance(_gift_rule, dict):
        _gift_rule.setdefault('enabled', True)
TIMER_SETTINGS['coin_seconds'] = max(1.0, min(10.0, float(TIMER_SETTINGS.get('coin_seconds', 1))))
TIMER_SETTINGS['follow_seconds'] = max(60.0, min(1800.0, float(TIMER_SETTINGS.get('follow_seconds', 60))))
TIMER_SETTINGS['like_seconds'] = max(0.001, min(0.030, float(TIMER_SETTINGS.get('like_seconds', 0.001))))
try:
    timer_reset(max(1, float(TIMER_SETTINGS.get('start_minutes', 10))) * 60)
except Exception:
    timer_reset(600)
VOLUMEN = config['volumen']
VOLUMEN_ALERTAS = config.get('volumen_alertas', 0.8)
VELOCIDAD_AUDIO = config['velocidad']
VOZ_TTS = config['voz']
TONO_TTS = config.get('tono', '+0Hz')
HISTORIAL_RECIENTE = deque(maxlen=20)

# Anti-spam de alertas de regalos:
# evita reproducir repetidamente la misma alerta cuando TikTok entrega
# muchos eventos consecutivos del mismo regalo.
ANTISPAM_REGALOS_SEGUNDOS = 5.0
ULTIMAS_ALERTAS_REGALO = {}
ULTIMAS_ALERTAS_EMOTE = {}

TIEMPO_INICIO = time.time()
CONTADOR_LIKES_GENERAL = 0
LIKES_POR_USUARIO = defaultdict(int)          # Likes acumulados durante todo el Live
DONACIONES_POR_USUARIO = defaultdict(int)      # Monedas/coins aportadas mediante regalos durante el Live
LIKES_META_POR_USUARIO = defaultdict(int)      # Progreso independiente para la alerta por persona
AVATARES_POR_USUARIO = {}
NOMBRES_POR_USUARIO = {}
ULTIMO_REGALO = None
ULTIMO_SEGUIDOR = None
ULTIMA_ACCION = None
ULTIMO_LIKE_META = None
CANCION_ACTUAL_WIDGET = {"title": "", "user": "", "duration": 0, "started_at": 0, "cover": ""}
STATS = {'comentarios': 0, 'regalos': 0, 'follows': 0, 'likes_totales': 0, 'viewers': 0}
# El mezclador de pygame funciona de forma independiente de la ventana Tk.
# Reservamos canales suficientes para que TTS y alertas puedan solaparse.
pygame.mixer.init()
pygame.mixer.set_num_channels(16)

# Los hilos de audio no deben leer controles Tk directamente.
AUDIO_CONFIG_LOCK = threading.RLock()
AUDIO_CONFIG = {
    'voz': VOZ_TTS,
    'velocidad': VELOCIDAD_AUDIO,
    'tono': TONO_TTS,
    'motor': config.get('motor_tts', 'Edge TTS'),
    'volumen_tts': float(VOLUMEN),
    'volumen_alertas': float(VOLUMEN_ALERTAS),
}

def actualizar_audio_config_cache(panel):
    # Esta función se invoca desde el hilo principal de Tk.
    try:
        nuevos = {
            'voz': panel.combo_voz.get(),
            'velocidad': panel.combo_vel.get(),
            'tono': panel.combo_tono.get(),
            'motor': panel.combo_motor_tts.get() if hasattr(panel, 'combo_motor_tts') else 'Edge TTS',
            'volumen_tts': float(panel.slider_volumen.get()),
            'volumen_alertas': float(panel.slider_volumen_alertas.get()),
        }
        with AUDIO_CONFIG_LOCK:
            AUDIO_CONFIG.update(nuevos)
    except Exception:
        pass

cola_mensajes = queue.Queue(maxsize=50)

# Servidor local para overlays/widgets.
threading.Thread(target=run_flask_server, daemon=True).start()
def reproducir_sonido_url(origen):
    """Reproduce una alerta desde una URL HTTP/HTTPS o desde un archivo local."""
    origen = str(origen or '').strip().strip('"')
    if not origen:
        gui.agregar_log('[Alerta Audio]: No se indicó ningún audio.')
        return

    # También acepta rutas file://.
    if origen.lower().startswith('file://'):
        origen = urllib.parse.unquote(urllib.parse.urlparse(origen).path)
        if os.name == 'nt' and origen.startswith('/') and len(origen) > 2 and origen[2] == ':':
            origen = origen[1:]

    es_url = origen.lower().startswith(('http://', 'https://'))

    def _stream_and_play():
        audio_buffer = None
        try:
            if es_url:
                target_url = origen
                if 'myinstants.com' in target_url and not target_url.lower().endswith('.mp3'):
                    slug = target_url.rstrip('/').split('/')[-1]
                    target_url = f'https://www.myinstants.com/media/sounds/{slug}.mp3'
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                    'Accept': 'audio/mpeg, audio/*;q=0.9, */*;q=0.8',
                    'Referer': 'https://www.myinstants.com/'
                }
                req = urllib.request.Request(target_url, headers=headers)
                with urllib.request.urlopen(req, timeout=5) as response:
                    audio_bytes = response.read()
                if not audio_bytes:
                    gui.agregar_log('[Error Audio]: El archivo remoto está vacío.')
                    return
                audio_buffer = io.BytesIO(audio_bytes)
                sonido = pygame.mixer.Sound(audio_buffer)
            else:
                ruta = os.path.abspath(os.path.expanduser(origen))
                if not os.path.isfile(ruta):
                    gui.agregar_log(f'[Error Audio]: No existe el archivo local: {ruta}')
                    return
                sonido = pygame.mixer.Sound(ruta)

            canal = pygame.mixer.find_channel(True)
            if canal:
                with AUDIO_CONFIG_LOCK:
                    volumen_alertas_real = float(AUDIO_CONFIG.get('volumen_alertas', 0.8)) * 0.75
                canal.set_volume(volumen_alertas_real)
                canal.play(sonido)
            else:
                gui.agregar_log('[Error Audio]: Sin canales disponibles.')
        except Exception as e:
            gui.agregar_log(f'[Error Audio]: {e}')
        finally:
            if audio_buffer is not None:
                try:
                    audio_buffer.close()
                except Exception:
                    pass

    threading.Thread(target=_stream_and_play, daemon=True).start()


def seleccionar_audio_local(entry):
    """Selecciona un archivo local y coloca su ruta en el campo de audio."""
    try:
        ruta = filedialog.askopenfilename(
            title='Seleccionar sonido de alerta',
            filetypes=[
                ('Archivos de audio', '*.mp3 *.wav *.ogg *.oga *.flac'),
                ('MP3', '*.mp3'),
                ('WAV', '*.wav'),
                ('OGG', '*.ogg *.oga'),
                ('Todos los archivos', '*.*')
            ]
        )
        if ruta:
            entry.delete(0, tk.END)
            entry.insert(0, ruta)
    except Exception as e:
        gui.agregar_log(f'[Error Selector Audio]: {e}')

def extraer_catalogo_regalos_tiktok(client):
    """Extrae todos los regalos devueltos por TikTokLive."""
    encontrados = {}
    vistos = set()

    def recorrer(obj):
        if obj is None or isinstance(obj, (str, bytes, int, float, bool)):
            return
        try:
            oid = id(obj)
            if oid in vistos:
                return
            vistos.add(oid)
            if len(vistos) > 20000:
                return
        except Exception:
            pass

        if isinstance(obj, dict):
            nombre = (obj.get("name") or obj.get("gift_name") or obj.get("giftName")
                      or obj.get("gift_name_text") or obj.get("display_name"))
            gid = (obj.get("gift_id") or obj.get("giftId") or obj.get("id")
                   or obj.get("giftID"))
            if nombre:
                nombre = str(nombre).strip()
                if nombre:
                    gid = str(gid or nombre)
                    imagen = obj.get("image") or obj.get("icon") or obj.get("gift_image") or obj.get("giftImage")
                    url_imagen = ""
                    if isinstance(imagen, dict):
                        urls = imagen.get("url_list") or imagen.get("urlList") or imagen.get("urls") or []
                        url_imagen = (urls[0] if isinstance(urls, (list, tuple)) and urls else imagen.get("url") or imagen.get("uri") or "")
                    elif isinstance(imagen, str):
                        url_imagen = imagen
                    encontrados[gid] = {"id": gid, "name": nombre, "image_url": str(url_imagen or "")}
            for value in obj.values():
                recorrer(value)
            return

        if isinstance(obj, (list, tuple, set)):
            for item in obj:
                recorrer(item)
            return

        try:
            nombre = (getattr(obj, "name", None) or getattr(obj, "gift_name", None)
                      or getattr(obj, "giftName", None) or getattr(obj, "display_name", None))
            gid = (getattr(obj, "gift_id", None) or getattr(obj, "giftId", None)
                   or getattr(obj, "id", None))
            if nombre:
                nombre = str(nombre).strip()
                if nombre:
                    gid = str(gid or nombre)
                    imagen = (getattr(obj, "image", None) or getattr(obj, "icon", None)
                              or getattr(obj, "gift_image", None) or getattr(obj, "giftImage", None))
                    urls = getattr(imagen, "url_list", None) or getattr(imagen, "urlList", None)
                    url_imagen = (urls[0] if isinstance(urls, (list, tuple)) and urls else
                                  getattr(imagen, "url", "") or getattr(imagen, "uri", ""))
                    encontrados[gid] = {"id": gid, "name": nombre, "image_url": str(url_imagen or "")}
        except Exception:
            pass

        for attr in ("gift", "info", "gift_info", "gifts", "available_gifts",
                     "gift_list", "giftList", "items", "data", "list", "gifts_info"):
            try:
                value = getattr(obj, attr, None)
                if value is not None:
                    recorrer(value)
            except Exception:
                pass

    try:
        recorrer(getattr(client, "gift_info", None))
    except Exception:
        pass

    for attr in ("available_gifts", "gifts", "gift_list"):
        try:
            recorrer(getattr(client, attr, None))
        except Exception:
            pass

    unicos = {}
    for item in encontrados.values():
        nombre = item["name"].strip()
        if nombre:
            unicos[nombre.casefold()] = {"id": item["id"], "name": nombre, "image_url": item.get("image_url", "")}
    return sorted(unicos.values(), key=lambda x: x["name"].casefold())

CATALOGO_REGALOS_INICIAL = [
    "Rose", "TikTok", "GG", "You're Awesome", "Ice Cream Cone",
    "Shining Starlight", "Creeper", "Birthday Cake", "Lucky Pig", "Pop",
    "Freestyle", "Wink Wink", "Oldies", "Glow Stick", "Love You So...",
    "Okay", "Finger Heart", "Ice Cream", "Peach", "Hand Heart",
    "Overreact", "Name Shoutout", "Rosa", "Shamrock", "Friendship Necklace",
    "Slow Motion", "Drip Brewing", "Perfume", "Journey Pass", "Bravo!",
    "Little Kisses", "Doughnut", "Takoyaki", "Family", "Fireworks",
    "Exclusive Space", "Diamond", "Party Laser", "Wedding", "Chasing the Dream",
    "Future Encounter", "Racing Debut", "Shooting Stars", "Cooper Flies",
    "Jollie's Heartland", "Sage's Coinbot", "Wave Lights", "Stars Honor",
    "Motorcycle", "Pink Dream", "Ice Cream Truck", "Love in Sunset",
    "Party Bus", "Meteor Shower", "Hip-Hop Hen", "Private Jet",
    "Hero Space Ship", "Flying Jets", "Star Hero Stage", "Strong Finish",
    "Sports Car", "Interstellar", "Sunset Speedway", "Superstar",
    "TikTok Shuttle", "Phoenix", "Capybara"
]

def catalogo_regalos_inicial():
    return [{"id": nombre, "name": nombre, "image_url": ""} for nombre in sorted(set(CATALOGO_REGALOS_INICIAL), key=str.casefold)]

def nombre_regalo_normalizado(nombre):
    return re.sub(r"\s+"," ",str(nombre or "").strip()).casefold()


class SelectorRegaloGrafico:
    """Selector visual paginado: descarga miniaturas solo para los 25 regalos visibles."""
    POR_PAGINA = 25

    def __init__(self, master, owner, valor=""):
        self.owner, self.valor = owner, str(valor or "")
        self.btn = tk.Button(master, text=self._texto(), width=22, anchor="w",
            bg="#313244", fg="#cdd6f4", activebackground="#45475a",
            activeforeground="white", relief="flat",
            font=(getattr(owner, "fuente_actual", "Segoe UI"), 8), command=self.abrir)

    def _texto(self):
        return ("🎁  " + self.valor) if self.valor else "🎁  Seleccionar regalo"

    def pack(self, *args, **kwargs):
        return self.btn.pack(*args, **kwargs)

    def get(self):
        return self.valor

    def set(self, valor):
        self.valor = str(valor or "")
        try: self.btn.config(text=self._texto())
        except Exception: pass

    def __setitem__(self, key, value):
        # Compatibilidad con el antiguo Combobox; el selector consulta el catálogo del panel.
        pass

    def abrir(self):
        catalogo = list(getattr(self.owner, "catalogo_regalos", []) or [])
        unicos = {str(x.get("name","")).casefold(): x for x in catalogo
                  if isinstance(x, dict) and x.get("name")}
        catalogo = sorted(unicos.values(), key=lambda x: str(x.get("name","")).casefold())
        if self.valor and self.valor.casefold() not in unicos:
            catalogo.append({"id": self.valor, "name": self.valor, "image_url": ""})

        win = tk.Toplevel(self.btn.winfo_toplevel())
        win.title("Seleccionar regalo")
        win.configure(bg="#1e1e2e")
        win.transient(self.btn.winfo_toplevel())
        win.geometry("560x500")
        win.minsize(480, 420)

        tk.Label(win, text=f"🎁 Regalos disponibles: {len(catalogo)}",
                 bg="#1e1e2e", fg="#cdd6f4", font=("Segoe UI",10,"bold")
                 ).pack(anchor="w", padx=12, pady=(12,6))
        buscar = tk.StringVar()
        search = tk.Entry(win, textvariable=buscar, bg="#313244", fg="#cdd6f4",
                          insertbackground="white", relief="flat")
        search.pack(fill="x", padx=12, pady=(0,8), ipady=6)
        grid = tk.Frame(win, bg="#1e1e2e")
        grid.pack(fill="both", expand=True, padx=10, pady=4)
        nav = tk.Frame(win, bg="#1e1e2e")
        nav.pack(fill="x", padx=12, pady=10)
        state = {"page":0, "items":catalogo}
        photos = {}
        status = tk.Label(nav, text="", bg="#1e1e2e", fg="#a6adc8")
        status.pack(side="left")
        prev = tk.Button(nav, text="‹ Anterior", bg="#45475a", fg="white", relief="flat")
        nxt = tk.Button(nav, text="Siguiente ›", bg="#45475a", fg="white", relief="flat")
        nxt.pack(side="right", padx=(5,0)); prev.pack(side="right")

        def choose(item):
            self.set(item.get("name",""))
            win.destroy()

        def load_thumb(item, button, page_token):
            url = str(item.get("image_url") or "")
            if not url.startswith(("http://","https://")): return
            def worker():
                try:
                    req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=5) as response:
                        raw = response.read(256*1024)
                    def apply():
                        if not win.winfo_exists() or page_token != state["page"]: return
                        try:
                            surf = pygame.image.load(io.BytesIO(raw))
                            w,h = surf.get_size()
                            if not w or not h: return
                            scale = min(44/w,44/h,1)
                            surf = pygame.transform.smoothscale(surf,(max(1,int(w*scale)),max(1,int(h*scale))))
                            buf=io.BytesIO(); pygame.image.save(surf,buf,"gift.png")
                            photo=tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
                            photos[id(button)] = photo
                            button.config(image=photo, compound="top", text=item.get("name","Regalo"))
                        except Exception: pass
                    self.owner.root.after(0,apply)
                except Exception: pass
            threading.Thread(target=worker,daemon=True).start()

        def render():
            for child in grid.winfo_children(): child.destroy()
            photos.clear()
            items=state["items"]; pages=max(1,(len(items)+24)//25)
            state["page"]=max(0,min(state["page"],pages-1))
            start=state["page"]*25
            visible=items[start:start+25]
            status.config(text=f"Página {state['page']+1} de {pages}  •  {len(items)} regalos")
            prev.config(state="normal" if state["page"] else "disabled")
            nxt.config(state="normal" if state["page"]<pages-1 else "disabled")
            for i,item in enumerate(visible):
                r,c=divmod(i,5)
                b=tk.Button(grid,text="🎁\n"+str(item.get("name","Regalo")),
                    width=13,height=4,wraplength=88,bg="#313244",fg="#cdd6f4",
                    activebackground="#45475a",activeforeground="white",relief="flat",
                    font=("Segoe UI",8),command=lambda x=item:choose(x))
                b.grid(row=r,column=c,padx=3,pady=3,sticky="nsew")
                load_thumb(item,b,state["page"])
            for c in range(5): grid.grid_columnconfigure(c,weight=1,uniform="gift")
            for r in range(5): grid.grid_rowconfigure(r,weight=1,uniform="gift")

        def move(delta):
            state["page"] += delta
            render()
        prev.config(command=lambda:move(-1)); nxt.config(command=lambda:move(1))
        def filter_items(*_):
            q=buscar.get().strip().casefold()
            state["items"]=[x for x in catalogo if q in str(x.get("name","")).casefold()]
            state["page"]=0; render()
        buscar.trace_add("write",filter_items)
        render(); search.focus_set()


class SelectorStickerGrafico:
    """Selector visual de stickers, paginado y con miniaturas bajo demanda."""
    POR_PAGINA = 25

    def __init__(self, master, owner, valor="", on_select=None):
        self.owner = owner
        self.valor = str(valor or "")
        self.on_select = on_select
        self.btn = tk.Button(master, text=self._texto(), width=19, anchor="w",
            bg="#313244", fg="#cdd6f4", activebackground="#45475a",
            activeforeground="white", relief="flat",
            font=(getattr(owner, "fuente_actual", "Segoe UI"), 8),
            command=self.abrir)

    def _texto(self):
        return ("🖼  " + self.valor) if self.valor else "🖼  Seleccionar sticker"

    def pack(self, *args, **kwargs):
        return self.btn.pack(*args, **kwargs)

    def get(self):
        return self.valor

    def set(self, valor):
        self.valor = str(valor or "")
        try: self.btn.config(text=self._texto())
        except Exception: pass

    def __setitem__(self, key, value):
        # Compatibilidad con el antiguo Combobox.
        pass

    def abrir(self):
        catalogo = list(getattr(self.owner, "catalogo_emotes_personalizados", []) or [])
        unicos = {}
        for item in catalogo:
            if isinstance(item, dict) and item.get("name"):
                unicos[str(item["name"]).casefold()] = item
        catalogo = sorted(unicos.values(), key=lambda x: str(x.get("name","")).casefold())
        if self.valor and self.valor.casefold() not in unicos:
            catalogo.append({"key": "", "id": "", "url": "", "name": self.valor})

        win = tk.Toplevel(self.btn.winfo_toplevel())
        win.title("Seleccionar sticker")
        win.configure(bg="#1e1e2e")
        win.transient(self.btn.winfo_toplevel())
        win.geometry("560x500")
        win.minsize(480, 420)

        tk.Label(win, text=f"🖼 Stickers detectados: {len(catalogo)}",
                 bg="#1e1e2e", fg="#cdd6f4",
                 font=("Segoe UI",10,"bold")).pack(anchor="w", padx=12, pady=(12,6))
        buscar = tk.StringVar()
        search = tk.Entry(win, textvariable=buscar, bg="#313244", fg="#cdd6f4",
                          insertbackground="white", relief="flat")
        search.pack(fill="x", padx=12, pady=(0,8), ipady=6)
        grid = tk.Frame(win, bg="#1e1e2e")
        grid.pack(fill="both", expand=True, padx=10, pady=4)
        nav = tk.Frame(win, bg="#1e1e2e")
        nav.pack(fill="x", padx=12, pady=10)
        state = {"page":0, "items":catalogo}
        photos = {}
        status = tk.Label(nav, text="", bg="#1e1e2e", fg="#a6adc8")
        status.pack(side="left")
        prev = tk.Button(nav, text="‹ Anterior", bg="#45475a", fg="white", relief="flat")
        nxt = tk.Button(nav, text="Siguiente ›", bg="#45475a", fg="white", relief="flat")
        nxt.pack(side="right", padx=(5,0))
        prev.pack(side="right")

        def choose(item):
            self.set(item.get("name",""))
            if callable(self.on_select):
                self.on_select(item)
            win.destroy()

        def load_thumb(item, button, page_token):
            url = str(item.get("url") or "")
            if not url.startswith(("http://","https://")):
                return
            def worker():
                try:
                    req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=5) as response:
                        raw = response.read(256*1024)
                    def apply():
                        if not win.winfo_exists() or page_token != state["page"]:
                            return
                        try:
                            surf = pygame.image.load(io.BytesIO(raw))
                            w,h = surf.get_size()
                            if not w or not h: return
                            scale = min(44/w,44/h,1)
                            surf = pygame.transform.smoothscale(
                                surf,(max(1,int(w*scale)),max(1,int(h*scale))))
                            buf=io.BytesIO()
                            pygame.image.save(surf,buf,"sticker.png")
                            photo=tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
                            photos[id(button)] = photo
                            button.config(image=photo, compound="top",
                                          text=item.get("name","Sticker"))
                        except Exception:
                            pass
                    self.owner.root.after(0,apply)
                except Exception:
                    pass
            threading.Thread(target=worker,daemon=True).start()

        def render():
            for child in grid.winfo_children():
                child.destroy()
            photos.clear()
            total = len(state["items"])
            pages = max(1,(total+self.POR_PAGINA-1)//self.POR_PAGINA)
            state["page"] = max(0,min(state["page"],pages-1))
            start = state["page"]*self.POR_PAGINA
            visible = state["items"][start:start+self.POR_PAGINA]
            status.config(text=f"Página {state['page']+1} de {pages}  •  {total} stickers")
            prev.config(state="normal" if state["page"] else "disabled")
            nxt.config(state="normal" if state["page"] < pages-1 else "disabled")
            for i,item in enumerate(visible):
                row,col=divmod(i,5)
                b=tk.Button(grid,text="🖼\n"+str(item.get("name","Sticker")),
                    width=13,height=4,wraplength=88,bg="#313244",fg="#cdd6f4",
                    activebackground="#45475a",activeforeground="white",
                    relief="flat",font=("Segoe UI",8),
                    command=lambda x=item: choose(x))
                b.grid(row=row,column=col,padx=3,pady=3,sticky="nsew")
                load_thumb(item,b,state["page"])
            for col in range(5):
                grid.grid_columnconfigure(col,weight=1,uniform="sticker")
            for row in range(5):
                grid.grid_rowconfigure(row,weight=1,uniform="sticker")

        def change(delta):
            state["page"] += delta
            render()

        def filter_items(*_):
            q=buscar.get().strip().casefold()
            state["items"]=[x for x in catalogo if q in str(x.get("name","")).casefold()]
            state["page"]=0
            render()

        prev.config(command=lambda: change(-1))
        nxt.config(command=lambda: change(1))
        buscar.trace_add("write",filter_items)
        render()
        search.focus_set()


class PanelControl:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title('TikTok Live Bot - Multiplataforma')
        self.root.geometry('640x980')
        self.root.configure(bg='#1e1e2e')
        self.root.protocol('WM_DELETE_WINDOW', self.al_cerrar)
        self.proceso_actual = psutil.Process(os.getpid())
        self.tiempo_conexion_inicio = None
        self.audio_pausado = False
        self.restringir_subs = tk.BooleanVar(value=config['restringir_subs'])
        self.restringir_mods = tk.BooleanVar(value=config['restringir_mods'])
        self.restringir_lista = tk.BooleanVar(value=config['restringir_lista'])
        self.no_leer_usuario = tk.BooleanVar(value=config.get('no_leer_usuario', False))
        self.no_leer_respuestas = tk.BooleanVar(value=config.get('no_leer_respuestas', False))
        self.alerta_regalos = tk.BooleanVar(value=config.get('alerta_regalos', True))
        self.agradecer_regalos = tk.BooleanVar(value=config.get('agradecer_regalos', True))
        self.alerta_follows = tk.BooleanVar(value=config.get('alerta_follows', True))
        self.alerta_likes_general = tk.BooleanVar(value=config.get('alerta_likes_general', True))
        self.repetir_likes_general = tk.BooleanVar(value=config.get('repetir_likes_general', True))
        self.alerta_likes_persona = tk.BooleanVar(value=config.get('alerta_likes_persona', True))
        self.repetir_likes_persona = tk.BooleanVar(value=config.get('repetir_likes_persona', True))
        self.client_tiktok = None
        self.conectado = False
        self.tiktok_stop_requested = False
        self.tiktok_connection_id = 0
        self._timer_regalos = None
        self.fuente_actual = config.get('fuente_interfaz', 'Segoe UI')
        style = ttk.Style()
        style.theme_use('default')
        style.configure('TFrame', background='#1e1e2e')
        style.configure('TLabelframe', background='#1e1e2e', foreground='#cdd6f4')
        style.configure('TLabelframe.Label', background='#1e1e2e', foreground='#cdd6f4', font=(self.fuente_actual, 9, 'bold'))
        style.configure('TLabel', background='#1e1e2e', foreground='#cdd6f4', font=(self.fuente_actual, 9))
        style.configure('TCheckbutton', background='#1e1e2e', foreground='#cdd6f4', font=(self.fuente_actual, 9))
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=5)
        self.tab_principal = ttk.Frame(self.notebook)
        self.tab_tts = ttk.Frame(self.notebook)
        self.tab_filtros = ttk.Frame(self.notebook)
        self.tab_alertas = ttk.Frame(self.notebook)
        self.tab_widgets = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_principal, text=' Dashboard ')
        self.notebook.add(self.tab_tts, text=' Voz y TTS ')
        self.notebook.add(self.tab_filtros, text=' Filtros y Fuente ')
        self.notebook.add(self.tab_alertas, text=' Alertas ')
        self.notebook.add(self.tab_widgets, text=' Widgets / Overlay ')
        frame_conexion = ttk.LabelFrame(self.tab_principal, text=' Conexión a Live ')
        frame_conexion.pack(fill='x', padx=10, pady=5)
        f_user = ttk.Frame(frame_conexion)
        f_user.pack(fill='x', padx=10, pady=8)
        ttk.Label(f_user, text='Usuario Live:').pack(side='left')
        self.entry_user = tk.Entry(f_user, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 10), relief='flat')
        self.entry_user.insert(0, config['usuario'])
        self.entry_user.pack(side='left', fill='x', expand=True, padx=10)
        self.btn_conectar = tk.Button(f_user, text='Conectar Live', bg='#a6e3a1', fg='#11111b', relief='flat', command=self.alternar_conexion, font=(self.fuente_actual, 9, 'bold'))
        self.btn_conectar.pack(side='right')
        frame_estado = ttk.Frame(self.tab_principal)
        frame_estado.pack(fill='x', padx=10, pady=2)
        self.lbl_estado = tk.Label(frame_estado, text='Estado: Desconectado', fg='#f38ba8', bg='#1e1e2e', font=(self.fuente_actual, 10, 'bold'))
        self.lbl_estado.pack(side='left')
        self.lbl_ram = ttk.Label(frame_estado, text='RAM: 0.0 MB')
        self.lbl_ram.pack(side='right', padx=(10, 0))
        self.lbl_cola = ttk.Label(frame_estado, text='En cola: 0/50')
        self.lbl_cola.pack(side='right')
        frame_tiempo = ttk.Frame(self.tab_principal)
        frame_tiempo.pack(fill='x', padx=10, pady=2)
        self.lbl_tiempo_live = tk.Label(frame_tiempo, text='Live activo: 00:00:00', fg='#89b4fa', bg='#1e1e2e', font=(self.fuente_actual, 10, 'bold'))
        self.lbl_tiempo_live.pack(side='left')
        frame_stats = ttk.LabelFrame(self.tab_principal, text=' Estadísticas del Stream ')
        frame_stats.pack(fill='x', padx=10, pady=5)

        # Cabecera compacta del resumen, inspirada en el panel de referencia.
        stats_header = tk.Frame(frame_stats, bg='#1e1e2e')
        stats_header.pack(fill='x', padx=8, pady=(5, 3))
        tk.Label(stats_header, text='RESUMEN DEL LIVE', bg='#1e1e2e',
                 fg='#cdd6f4', font=(self.fuente_actual, 9, 'bold')).pack(side='left')
        self.lbl_stats_status = tk.Label(stats_header, text='● DESCONECTADO',
                 bg='#1e1e2e', fg='#6c7086', font=(self.fuente_actual, 9, 'bold'))
        self.lbl_stats_status.pack(side='right')

        stats_grid = tk.Frame(frame_stats, bg='#313244', bd=0)
        stats_grid.pack(fill='x', padx=8, pady=(0, 5))
        stats_grid.grid_columnconfigure((0, 1, 2), weight=1, uniform='stats')

        def crear_stat_card(row, col, titulo, valor, color, attr):
            card = tk.Frame(stats_grid, bg='#11111b', padx=7, pady=5,
                            highlightbackground='#292938', highlightthickness=1)
            card.grid(row=row, column=col, sticky='nsew', padx=1, pady=1)
            tk.Label(card, text=titulo.upper(), bg='#11111b', fg='#a6adc8',
                     font=(self.fuente_actual, 8), anchor='w').pack(fill='x')
            label = tk.Label(card, text=str(valor), bg='#11111b', fg=color,
                             font=(self.fuente_actual, 16, 'bold'), anchor='w')
            label.pack(fill='x', pady=(1, 0))
            setattr(self, attr, label)

        crear_stat_card(0, 0, 'Viewers', 0, '#89b4fa', 'lbl_stat_viewers')
        crear_stat_card(0, 1, 'Likes', 0, '#f5c2e7', 'lbl_stat_likes')
        crear_stat_card(0, 2, 'Follows', 0, '#a6e3a1', 'lbl_stat_follows')
        crear_stat_card(1, 0, 'Regalos · unidades', 0, '#fab387', 'lbl_stat_gifts')
        crear_stat_card(1, 1, 'Chat leído', 0, '#cba6f7', 'lbl_stat_chat')
        crear_stat_card(1, 2, 'Eventos registrados', 0, '#94e2d5', 'lbl_stat_activity')

        self.lbl_stats_note = tk.Label(frame_stats,
                 text='Desconectado · se conservan los últimos contadores recibidos',
                 bg='#1e1e2e', fg='#6c7086', anchor='w',
                 font=(self.fuente_actual, 8))
        self.lbl_stats_note.pack(fill='x', padx=8, pady=(0, 4))
        frame_log = ttk.LabelFrame(self.tab_principal, text=' Registro de Eventos y Chat ')
        frame_log.pack(fill='both', expand=True, padx=10, pady=5)
        self.log_box = scrolledtext.ScrolledText(frame_log, height=10, bg='#11111b', fg='#a6e3a1', insertbackground='white', font=(self.fuente_actual, 9), relief='flat')
        self.log_box.pack(padx=8, pady=5, fill='both', expand=True)
        f_log_acc = ttk.Frame(frame_log)
        f_log_acc.pack(fill='x', padx=8, pady=5)
        btn_guardar_log = tk.Button(f_log_acc, text='Guardar Registro (.txt)', bg='#89b4fa', fg='#11111b', relief='flat', command=self.exportar_log, font=(self.fuente_actual, 8, 'bold'))
        btn_guardar_log.pack(side='left', padx=2)
        btn_borrar_log = tk.Button(f_log_acc, text='Limpiar Cuadro', bg='#f38ba8', fg='#11111b', relief='flat', command=self.limpiar_cuadro_log, font=(self.fuente_actual, 8, 'bold'))
        btn_borrar_log.pack(side='right', padx=2)
        frame_audio_cfg = ttk.LabelFrame(self.tab_tts, text=' Parámetros de Síntesis de Voz ')
        frame_audio_cfg.pack(fill='x', padx=10, pady=5)
        f_vol = ttk.Frame(frame_audio_cfg)
        f_vol.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_vol, text='Volumen TTS/General:').pack(side='left')
        self.slider_volumen = ttk.Scale(f_vol, from_=0.0, to=1.0, value=VOLUMEN, command=self.cambiar_volumen)
        self.slider_volumen.pack(side='left', fill='x', expand=True, padx=10)
        f_motor = ttk.Frame(frame_audio_cfg)
        f_motor.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_motor, text='Motor de voz:').pack(side='left')
        self.combo_motor_tts = ttk.Combobox(f_motor, values=['Edge TTS', 'gTTS'], state='readonly', width=14)
        self.combo_motor_tts.set(config.get('motor_tts', 'Edge TTS'))
        self.combo_motor_tts.pack(side='left', padx=8)
        ttk.Label(f_motor, text='Idioma gTTS:').pack(side='left', padx=(12, 0))
        self.combo_idioma_gtts = ttk.Combobox(f_motor, values=['es', 'es-us', 'en', 'pt', 'fr', 'de', 'it'], state='readonly', width=8)
        self.combo_idioma_gtts.set(config.get('idioma_gtts', 'es'))
        self.combo_idioma_gtts.pack(side='left', padx=5)
        f_voces = ttk.Frame(frame_audio_cfg)
        f_voces.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_voces, text='Voz Seleccionada:').pack(side='left')
        self.combo_voz = ttk.Combobox(f_voces, values=['es-MX-JorgeNeural', 'es-MX-DaliaNeural', 'es-ES-ElviraNeural', 'es-ES-AlvaroNeural', 'es-AR-TomasNeural', 'es-CL-LorenzoNeural'], state='readonly', width=22)
        self.combo_voz.set(VOZ_TTS)
        self.combo_voz.pack(side='left', padx=(5, 10))
        f_pitch_vel = ttk.Frame(frame_audio_cfg)
        f_pitch_vel.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_pitch_vel, text='Velocidad:').pack(side='left')
        self.combo_vel = ttk.Combobox(f_pitch_vel, values=['+0%', '+15%', '+30%', '+45%', '+60%', '+75%', '+90%', '+100%'], state='readonly', width=8)
        self.combo_vel.set(VELOCIDAD_AUDIO)
        self.combo_vel.pack(side='left', padx=5)
        ttk.Label(f_pitch_vel, text='Tono:').pack(side='left', padx=(15, 0))
        self.combo_tono = ttk.Combobox(f_pitch_vel, values=['-50Hz', '-45Hz', '-40Hz', '-35Hz', '-30Hz', '-25Hz', '-20Hz', '-15Hz', '-10Hz', '-5Hz', '+0Hz', '+5Hz', '+10Hz', '+15Hz', '+20Hz', '+25Hz', '+30Hz', '+35Hz', '+40Hz', '+45Hz', '+50Hz'], state='readonly', width=8)
        self.combo_tono.set(TONO_TTS)
        self.combo_tono.pack(side='left', padx=5)
        for combo_audio in (self.combo_motor_tts, self.combo_voz, self.combo_vel, self.combo_tono):
            combo_audio.bind('<<ComboboxSelected>>', self.actualizar_audio_cache_evento, add='+')
        f_limite = ttk.Frame(frame_audio_cfg)
        f_limite.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_limite, text='Máximo Caracteres por Mensaje:').pack(side='left')
        self.entry_limite = tk.Entry(f_limite, bg='#11111b', fg='#cdd6f4', insertbackground='white', width=8, relief='flat')
        self.entry_limite.insert(0, str(config.get('limite_caracteres', 100)))
        self.entry_limite.pack(side='left', padx=10)
        f_botones_tts = ttk.Frame(self.tab_tts)
        f_botones_tts.pack(fill='x', padx=10, pady=10)
        self.btn_pausa = tk.Button(f_botones_tts, text='Pausar TTS', bg='#f9e2af', fg='#11111b', relief='flat', command=self.conmutar_pausa, font=(self.fuente_actual, 9, 'bold'))
        self.btn_pausa.pack(side='left', fill='x', expand=True, padx=2)
        btn_test = tk.Button(f_botones_tts, text='Probar Audio', bg='#89b4fa', fg='#11111b', relief='flat', command=self.probar_audio, font=(self.fuente_actual, 9, 'bold'))
        btn_test.pack(side='left', fill='x', expand=True, padx=2)
        btn_limpiar = tk.Button(f_botones_tts, text='Vaciar Cola', bg='#f38ba8', fg='#11111b', relief='flat', command=self.vaciar_cola, font=(self.fuente_actual, 9, 'bold'))
        btn_limpiar.pack(side='left', fill='x', expand=True, padx=2)
        
        #Voz_Chat
        frame_tipografia = ttk.LabelFrame(self.tab_filtros, text=' Personalización de Fuente (GUI) ')
        frame_tipografia.pack(fill='x', padx=10, pady=5)
        f_font = ttk.Frame(frame_tipografia)
        f_font.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_font, text='Tipografía del sistema:').pack(side='left')
        fuentes_disponibles = sorted(font.families())
        self.combo_fuente = ttk.Combobox(f_font, values=fuentes_disponibles, state='readonly', width=22)
        self.combo_fuente.set(self.fuente_actual if self.fuente_actual in fuentes_disponibles else fuentes_disponibles[0])
        self.combo_fuente.pack(side='left', padx=10)
        btn_aplicar_fuente = tk.Button(f_font, text='Aplicar Fuente', bg='#89b4fa', fg='#11111b', relief='flat', command=self.aplicar_nueva_fuente, font=(self.fuente_actual, 8, 'bold'))
        btn_aplicar_fuente.pack(side='left')
        frame_filtros = ttk.LabelFrame(self.tab_filtros, text=' Restricciones de Lectura ')
        frame_filtros.pack(fill='x', padx=10, pady=5)
        f_chk = ttk.Frame(frame_filtros)
        f_chk.pack(fill='x', padx=10, pady=5)
        ttk.Checkbutton(f_chk, text='Suscritores/SupeFans', variable=self.restringir_subs).pack(side='left')
        ttk.Label(f_chk, text='Niv.').pack(side='left', padx=(10, 2))
        self.entry_nivel_sub = tk.Entry(f_chk, bg='#11111b', fg='#cdd6f4', insertbackground='white', width=4, relief='flat')
        self.entry_nivel_sub.insert(0, str(config.get('nivel_sub_minimo', 2)))
        self.entry_nivel_sub.pack(side='left', padx=(0, 15))
        ttk.Checkbutton(f_chk, text='Moderadores  ', variable=self.restringir_mods).pack(side='left', expand=True)
        ttk.Checkbutton(f_chk, text='Lista Blanca', variable=self.restringir_lista).pack(side='left', expand=True)
        f_chk_lectura = ttk.Frame(frame_filtros)
        f_chk_lectura.pack(fill='x', padx=10, pady=(0, 5))
        ttk.Checkbutton(
            f_chk_lectura,
            text='No leer usuario',
            variable=self.no_leer_usuario
        ).pack(side='left', expand=True)
        ttk.Checkbutton(
            f_chk_lectura,
            text='No leer menciones',
            variable=self.no_leer_respuestas
        ).pack(side='left', expand=True)
        f_lista = ttk.Frame(frame_filtros)
        f_lista.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_lista, text=' Lista Blanca ').pack(anchor='w')
        self.entry_lista = tk.Entry(f_lista, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 9), relief='flat')
        self.entry_lista.insert(0, config.get('lista_blanca', ''))
        self.entry_lista.pack(fill='x', pady=3)
        ttk.Label(
        f_lista, text="Ejemplo: (Usuario1, Usuario2)", foreground="#6c7086").pack(fill='x', padx=0, pady=(2, 5))
        
        frame_censura = ttk.LabelFrame(self.tab_filtros, text=' Filtro de Palabras Prohibidas ')
        frame_censura.pack(fill='x', padx=10, pady=5)
        f_cen = ttk.Frame(frame_censura)
        f_cen.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_cen, text='Palabras a omitir/censurar:').pack(anchor='w')
        self.entry_censura = tk.Entry(f_cen, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 9), relief='flat')
        self.entry_censura.insert(0, config.get('palabras_censuradas', ''))
        self.entry_censura.pack(fill='x', pady=3)
        ttk.Label(
        f_cen, text="Ejemplo: (Prohibida1, Prohibida2)", foreground="#6c7086").pack(fill='x', padx=0, pady=(2.5))
        
        frame_reemplazos = ttk.LabelFrame(self.tab_filtros, text=' Diccionario de Reemplazos ')
        frame_reemplazos.pack(fill='x', padx=10, pady=5)
        f_rep = ttk.Frame(frame_reemplazos)
        f_rep.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_rep, text='Reemplazar (Formato orig:nuevo):').pack(anchor='w')
        self.entry_reemplazos = tk.Entry(f_rep, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 9), relief='flat')
        self.entry_reemplazos.insert(0, config.get('reemplazos', ''))
        self.entry_reemplazos.pack(fill='x', pady=3)
        ttk.Label(
        f_rep, text="Ejemplo: (gg:yiyi, tqm:te quiero mucho)", foreground="#6c7086").pack(fill='x', padx=0, pady=(2.5))
        
        #Alertas y Eventos
        frame_alertas_audio = ttk.LabelFrame(self.tab_alertas, text=' Control de Sonidos MyInstants ')
        frame_alertas_audio.pack(fill='x', padx=10, pady=5)
        f_vol_alt = ttk.Frame(frame_alertas_audio)
        f_vol_alt.pack(fill='x', padx=10, pady=5)
        ttk.Label(f_vol_alt, text='Volumen Alertas:').pack(side='left')
        self.slider_volumen_alertas = ttk.Scale(
            f_vol_alt, from_=0.0, to=1.0, value=VOLUMEN_ALERTAS,
            command=self.cambiar_volumen_alertas
        )
        self.slider_volumen_alertas.pack(side='left', fill='x', expand=True, padx=10)
        f_reg = ttk.Frame(frame_alertas_audio)
        f_reg.pack(fill='x', padx=10, pady=5)
        ttk.Checkbutton(f_reg, text='Regalos:', variable=self.alerta_regalos).pack(side='left')
        
        self.entry_url_regalo = tk.Entry(f_reg, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 8), relief='flat')
        self.entry_url_regalo.insert(0, config.get('url_regalo', ''))
        self.entry_url_regalo.pack(side='left', fill='x', expand=True, padx=5)
        
        ttk.Checkbutton(f_reg, text='Agradecer por el regalo', variable=self.agradecer_regalos).pack(side='left', padx=(10,0))

        frame_regalos_personalizados = ttk.LabelFrame(self.tab_alertas, text=' Alertas de regalos independientes ')
        frame_regalos_personalizados.pack(fill='x', padx=10, pady=5)
        f_regalos_head = ttk.Frame(frame_regalos_personalizados); f_regalos_head.pack(fill='x', padx=5, pady=(5,2))
        ttk.Label(f_regalos_head,text='Regalo').pack(side='left',padx=(5,4))
        ttk.Label(f_regalos_head,text='Sonido (URL o archivo local)').pack(side='left',padx=(80,4))
        self.frame_regalos_personalizados=ttk.Frame(frame_regalos_personalizados); self.frame_regalos_personalizados.pack(fill='x',padx=5,pady=2)
        f_regalos_buttons=ttk.Frame(frame_regalos_personalizados); f_regalos_buttons.pack(fill='x',padx=5,pady=(3,6))
        self.btn_agregar_alerta_regalo=tk.Button(f_regalos_buttons,text='＋ Agregar ',bg='#a6e3a1',fg='#11111b',relief='flat',font=(self.fuente_actual,9,'bold'),command=self.agregar_alerta_regalo); self.btn_agregar_alerta_regalo.pack(side='left',padx=2)
        self.btn_actualizar_regalos=tk.Button(f_regalos_buttons,text='↻ Actualizar',bg='#89b4fa',fg='#11111b',relief='flat',font=(self.fuente_actual,9,'bold'),command=self.actualizar_catalogo_desde_tiktok); self.btn_actualizar_regalos.pack(side='left',padx=4)
        self.lbl_catalogo_regalos=ttk.Label(f_regalos_buttons,text=' Cargando catálogo inicial...')
        self.lbl_catalogo_regalos.pack(side='left',padx=8)
        self.alertas_regalos_personalizadas=[]; self.catalogo_regalos=catalogo_regalos_inicial()
        self.actualizar_catalogo_regalos(self.catalogo_regalos)
        self.cargar_alertas_regalos_personalizadas()

        frame_emotes_personalizados = ttk.LabelFrame(self.tab_alertas, text=' Alertas de Stickers')
        frame_emotes_personalizados.pack(fill='x', padx=10, pady=5)
        f_emotes_head = ttk.Frame(frame_emotes_personalizados)
        f_emotes_head.pack(fill='x', padx=5, pady=(5,2))
        ttk.Label(f_emotes_head, text='Sticker').pack(side='left', padx=(5,4))
        ttk.Label(f_emotes_head, text='Nombre').pack(side='left', padx=(55,4))
        ttk.Label(f_emotes_head, text='Sonido (URL o archivo local)').pack(side='left', padx=(45,4))
        self.frame_emotes_personalizados = ttk.Frame(frame_emotes_personalizados)
        self.frame_emotes_personalizados.pack(fill='x', padx=5, pady=2)
        f_emotes_buttons = ttk.Frame(frame_emotes_personalizados)
        f_emotes_buttons.pack(fill='x', padx=5, pady=(3,6))
        self.btn_agregar_alerta_emote = tk.Button(f_emotes_buttons, text='＋ Agregar ', bg='#a6e3a1', fg='#11111b', relief='flat', font=(self.fuente_actual,9,'bold'), command=self.agregar_alerta_emote)
        self.btn_agregar_alerta_emote.pack(side='left', padx=2)
        self.lbl_catalogo_emotes = ttk.Label(f_emotes_buttons, text='Esperando Stickers del Live...')
        self.lbl_catalogo_emotes.pack(side='left', padx=8)
        self.alertas_emotes_personalizadas = []
        self.catalogo_emotes_personalizados = []
        self.cargar_alertas_emotes_personalizadas()

        f_fol = ttk.Frame(frame_alertas_audio)
        f_fol.pack(fill='x', padx=10, pady=5)
        ttk.Checkbutton(f_fol, text='Follows:', variable=self.alerta_follows).pack(side='left')
        self.entry_url_follow = tk.Entry(f_fol, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 8), relief='flat')
        self.entry_url_follow.insert(0, config.get('url_follow', ''))
        self.entry_url_follow.pack(side='left', fill='x', expand=True, padx=5)
        tk.Button(f_fol, text='Subir Local', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_follow: seleccionar_audio_local(e)).pack(side='left', padx=2)
        tk.Button(f_fol, text='▶', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_follow: reproducir_sonido_url(e.get().strip())).pack(side='left', padx=2)
        frame_likes_gen = ttk.LabelFrame(self.tab_alertas, text=' Meta de Likes General ')
        frame_likes_gen.pack(fill='x', padx=10, pady=5)
        f_lik_gen_cfg = ttk.Frame(frame_likes_gen)
        f_lik_gen_cfg.pack(fill='x', padx=5, pady=3)
        ttk.Checkbutton(f_lik_gen_cfg, text='Activar', variable=self.alerta_likes_general).pack(side='left')
        ttk.Label(f_lik_gen_cfg, text='Cada:').pack(side='left', padx=(10, 2))
        self.entry_meta_likes_general = tk.Entry(f_lik_gen_cfg, bg='#11111b', fg='#cdd6f4', insertbackground='white', width=6, relief='flat')
        self.entry_meta_likes_general.insert(0, str(config.get('meta_likes_general', 100)))
        self.entry_meta_likes_general.pack(side='left', padx=(0, 10))
        ttk.Checkbutton(f_lik_gen_cfg, text='Repetir infinitamente', variable=self.repetir_likes_general).pack(side='left')
        f_lik_gen_url = ttk.Frame(frame_likes_gen)
        f_lik_gen_url.pack(fill='x', padx=5, pady=3)
        ttk.Label(f_lik_gen_url, text='Audio (URL/local):').pack(side='left')
        self.entry_url_like_general = tk.Entry(f_lik_gen_url, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 8), relief='flat')
        self.entry_url_like_general.insert(0, config.get('url_like_general', ''))
        self.entry_url_like_general.pack(side='left', fill='x', expand=True, padx=5)
        tk.Button(f_lik_gen_url, text='Subir Local', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_like_general: seleccionar_audio_local(e)).pack(side='left', padx=2)
        tk.Button(f_lik_gen_url, text='▶', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_like_general: reproducir_sonido_url(e.get().strip())).pack(side='left', padx=2)
        frame_likes_per = ttk.LabelFrame(self.tab_alertas, text=' Meta de Likes por Persona ')
        frame_likes_per.pack(fill='x', padx=10, pady=5)
        f_lik_per_cfg = ttk.Frame(frame_likes_per)
        f_lik_per_cfg.pack(fill='x', padx=5, pady=3)
        ttk.Checkbutton(f_lik_per_cfg, text='Activar', variable=self.alerta_likes_persona).pack(side='left')
        ttk.Label(f_lik_per_cfg, text='Cada:').pack(side='left', padx=(10, 2))
        self.entry_meta_likes_persona = tk.Entry(f_lik_per_cfg, bg='#11111b', fg='#cdd6f4', insertbackground='white', width=6, relief='flat')
        self.entry_meta_likes_persona.insert(0, str(config.get('meta_likes_persona', 50)))
        self.entry_meta_likes_persona.pack(side='left', padx=(0, 10))
        ttk.Checkbutton(f_lik_per_cfg, text='Repetir por usuario', variable=self.repetir_likes_persona).pack(side='left')
        f_lik_per_url = ttk.Frame(frame_likes_per)
        f_lik_per_url.pack(fill='x', padx=5, pady=3)
        ttk.Label(f_lik_per_url, text='Audio (URL/local):').pack(side='left')
        self.entry_url_like_persona = tk.Entry(f_lik_per_url, bg='#11111b', fg='#cdd6f4', insertbackground='white', font=(self.fuente_actual, 8), relief='flat')
        self.entry_url_like_persona.insert(0, config.get('url_like_persona', ''))
        self.entry_url_like_persona.pack(side='left', fill='x', expand=True, padx=5)
        tk.Button(f_lik_per_url, text='Subir Local', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_like_persona: seleccionar_audio_local(e)).pack(side='left', padx=2)
        tk.Button(f_lik_per_url, text='▶', width=3, bg='#89b4fa', fg='#11111b', relief='flat',
                  command=lambda e=self.entry_url_like_persona: reproducir_sonido_url(e.get().strip())).pack(side='left', padx=2)
        # Tab Widgets: cada widget usa su propia personalización.
        # No existe un tema/estilo global que se herede entre widgets.

        frame_urls = ttk.LabelFrame(self.tab_widgets, text="Overlays · diseños y personalización avanzada")
        frame_urls.pack(fill="both", expand=True, padx=10, pady=5)

        self.widget_configs = {}
        designs_saved = config.get("widget_designs", {})

        def _crear_widget_row_custom(parent, title_label, endpoint):
            f_box = ttk.LabelFrame(parent, text=f" {title_label} ")
            f_box.pack(fill="x", padx=5, pady=4)

            f_top = ttk.Frame(f_box)
            f_top.pack(fill="x", padx=5, pady=2)

            ttk.Label(f_top, text="Título:").pack(side="left")
            e_title = tk.Entry(f_top, bg="#11111b", fg="#cdd6f4", font=(self.fuente_actual, 8), width=18, relief="flat")
            e_title.insert(0, designs_saved.get(endpoint, {}).get("title", title_label))
            e_title.pack(side="left", padx=5)

            ttk.Label(f_top, text="Diseño:").pack(side="left", padx=(10, 0))
            # Cada endpoint solo debe ofrecer diseños que su plantilla realmente soporta.
            # Antes todos compartían la misma lista, aunque varios diseños no funcionaban
            # en Mis Acciones, Último Follower, Meta o Top Donadores.
            design_options = {
                "topliker": [
                    ("Clásico", "toplikes_custom"),
                    ("Halloween", "toplikes_dia_muertos"),
                    ("Navidad", "toplikes_navidad"),
                    ("Wapy", "catlove"),
                ],
                "topdonator": [("Clásico", "toplikes_custom"), ("Halloween", "topdonator_dia_muertos"), ("Wapy", "catlove")],
                "myactions": [("Clásico", "myactions"), ("Halloween", "myactions_halloween"), ("Navidad", "myactions_navidad"), ("Wapy", "catlove")],
                "lastfollower": [("Estándar", "standard"), ("Wapy", "catlove")],
                "goal": [("Clásico", "goal"), ("Halloween", "goal_starry_halloween"), ("Nieve", "goal_snow"), ("Wapy", "catlove")],
            }
            options = design_options.get(endpoint, [("Estándar", "standard")])
            labels_to_values = {label: value for label, value in options}
            values_to_labels = {value: label for label, value in options}
            c_design = ttk.Combobox(
                f_top,
                values=[label for label, _ in options],
                state="readonly", width=23
            )
            default_design = {
                "topliker": "toplikes_custom",
                "topdonator": "toplikes_custom",
                "myactions": "myactions",
                "lastfollower": "standard",
                "goal": "goal",
            }.get(endpoint, options[0][1])
            saved_design = designs_saved.get(endpoint, {}).get("design", default_design)
            # También migra valores guardados anteriormente y reemplaza opciones inválidas.
            if saved_design not in values_to_labels:
                saved_design = default_design if default_design in values_to_labels else options[0][1]
            c_design.set(values_to_labels[saved_design])
            c_design.pack(side="left", padx=5)

            # El límite de usuarios solo aplica a los rankings Top Likes y Top Donadores.
            # Meta / Goal permite definir la cantidad objetivo directamente desde este panel.
            e_max = None
            e_target = None
            if endpoint in ("topliker", "topdonator"):
                ttk.Label(f_top, text="Max Usr:").pack(side="left", padx=(10, 0))
                e_max = tk.Entry(f_top, bg="#11111b", fg="#cdd6f4", font=(self.fuente_actual, 8), width=4, relief="flat")
                e_max.insert(0, str(designs_saved.get(endpoint, {}).get("max", 5)))
                e_max.pack(side="left", padx=5)
            elif endpoint == "goal":
                ttk.Label(f_top, text="Cantidad de meta:").pack(side="left", padx=(10, 0))
                e_target = tk.Entry(f_top, bg="#11111b", fg="#cdd6f4", font=(self.fuente_actual, 8), width=7, relief="flat")
                e_target.insert(0, str(designs_saved.get(endpoint, {}).get("target", config.get("meta_follows", 100))))
                e_target.pack(side="left", padx=5)

            custom_saved = designs_saved.get(endpoint, {}).get("custom", {}) or {}
            custom_state = tk.StringVar(value="✓ Personalización")
            btn_custom = tk.Button(
                f_top, textvariable=custom_state, bg="#313244", fg="#cdd6f4",
                relief="flat", font=(self.fuente_actual, 8, "bold"),
                command=lambda ep=endpoint: self.abrir_personalizacion_widget(ep)
            )
            btn_custom.pack(side="right", padx=5)

            f_bot = ttk.Frame(f_box)
            f_bot.pack(fill="x", padx=5, pady=2)

            entry_url = tk.Entry(f_bot, bg="#11111b", fg="#cdd6f4", font=(self.fuente_actual, 8), relief="flat")
            entry_url.pack(side="left", fill="x", expand=True, padx=(0, 5))

            btn_copy = tk.Button(
                f_bot, text="Copiar", bg="#89b4fa", fg="#11111b", relief="flat",
                command=lambda: self.copiar_al_portapapeles(entry_url.get()),
                font=(self.fuente_actual, 8, "bold")
            )
            btn_copy.pack(side="right", padx=(4, 0))
            btn_preview = tk.Button(
                f_bot, text="Vista previa", bg="#cba6f7", fg="#181825", relief="flat",
                command=lambda e=entry_url: self.abrir_vista_previa_widget(e.get()),
                font=(self.fuente_actual, 8, "bold")
            )
            btn_preview.pack(side="right", padx=(4, 0))

            self.widget_configs[endpoint] = {
                "title_entry": e_title,
                "design_combo": c_design,
                "design_values": labels_to_values,
                "max_entry": e_max,
                "target_entry": e_target,
                "url_entry": entry_url,
                "custom": custom_saved,
                "custom_state": custom_state,
                "custom_button": btn_custom
            }

            # Actualización automática: cualquier cambio visible regenera la URL.
            auto_update = lambda _event=None, ep=endpoint: self.programar_actualizacion_urls_widgets(ep)
            c_design.bind("<<ComboboxSelected>>", auto_update)
            for field in (e_title, e_max, e_target):
                if field is not None:
                    field.bind("<KeyRelease>", auto_update)
                    field.bind("<FocusOut>", auto_update)

        _crear_widget_row_custom(frame_urls, "Top Likes", "topliker")
        _crear_widget_row_custom(frame_urls, "Top Donadores", "topdonator")
        _crear_widget_row_custom(frame_urls, "Mis Acciones", "myactions")
        _crear_widget_row_custom(frame_urls, "Último Follower", "lastfollower")
        _crear_widget_row_custom(frame_urls, "Meta / Goal", "goal")
        
        ttk.Label(
            frame_urls,
            text="✓ Actualización automática activada: las URLs cambian al modificar diseños o ajustes.",
            foreground="#a6e3a1"
        ).pack(anchor="w", padx=10, pady=5)

        self.actualizar_urls_widgets()

        # Temporizador interactivo inspirado en el overlay de referencia.
        timer_box = ttk.LabelFrame(self.tab_widgets, text="Temporizador de Stream")
        timer_box.pack(fill="x", padx=10, pady=6)
        timer_url_row = ttk.Frame(timer_box)
        timer_url_row.pack(fill="x", padx=6, pady=4)
        ttk.Label(timer_url_row, text="Overlay URL:").pack(side="left")
        self.timer_url_entry = tk.Entry(timer_url_row, bg="#11111b", fg="#cdd6f4", font=(self.fuente_actual, 8), relief="flat")
        timer_design_saved = config.get("timer_design", "Clasico")
        timer_design_row = ttk.Frame(timer_box)
        timer_design_row.pack(fill="x", padx=6, pady=(2, 4))
        ttk.Label(timer_design_row, text="Diseño del overlay:").pack(side="left")
        self.timer_design_combo = ttk.Combobox(
            timer_design_row, state="readonly", width=22,
            values=("Clásico", "Neón", "Cósmico", "Día de Muertos", "Minimalista", "Wapy")
        )
        timer_design_map = {
            "Clasico": "Clásico", "Clásico": "Clásico",
            "Neon": "Neón", "Neón": "Neón",
            "Cosmico": "Cósmico", "Cósmico": "Cósmico",
            "Dia de Muertos": "Día de Muertos", "Día de Muertos": "Día de Muertos",
            "Minimal": "Minimalista", "Minimalista": "Minimalista",
            "CatLove": "Wapy", "CatLove 🐱💜": "Wapy", "Wapy": "Wapy"
        }
        self.timer_design_combo.set(timer_design_map.get(timer_design_saved, "Clásico"))
        self.timer_design_combo.pack(side="left", padx=6)
        self.timer_design_combo.bind("<<ComboboxSelected>>", self.actualizar_url_timer_diseno)
        self.actualizar_url_timer_diseno()
        self.timer_url_entry.pack(side="left", fill="x", expand=True, padx=5)
        tk.Button(timer_url_row, text="Copiar", bg="#89b4fa", fg="#11111b", relief="flat",
                  command=lambda: self.copiar_al_portapapeles(self.timer_url_entry.get())).pack(side="left")
        tk.Button(timer_url_row, text="Vista previa", bg="#cba6f7", fg="#181825", relief="flat",
                  command=lambda: self.abrir_vista_previa_widget(self.timer_url_entry.get()),
                  font=(self.fuente_actual, 8, "bold")).pack(side="left", padx=(5, 0))
        timer_controls = ttk.Frame(timer_box)
        timer_controls.pack(fill="x", padx=6, pady=4)
        ttk.Label(timer_controls, text="Tiempo inicial:").pack(side="left")
        # Tres campos numéricos independientes: [HH]:[MM]:[SS].
        initial_time = formatear_tiempo_hms(
            float(TIMER_SETTINGS.get("start_minutes", 10)) * 60
        ).split(":")
        self.timer_start_hours = tk.Entry(
            timer_controls, width=3, justify="center", relief="solid", bd=1
        )
        self.timer_start_hours.insert(0, initial_time[0])
        self.timer_start_hours.pack(side="left", padx=(5, 1), ipady=3)
        ttk.Label(timer_controls, text=":", font=(self.fuente_actual, 11, "bold")).pack(side="left")
        self.timer_start_minutes_part = tk.Entry(
            timer_controls, width=3, justify="center", relief="solid", bd=1
        )
        self.timer_start_minutes_part.insert(0, initial_time[1])
        self.timer_start_minutes_part.pack(side="left", padx=1, ipady=3)
        ttk.Label(timer_controls, text=":", font=(self.fuente_actual, 11, "bold")).pack(side="left")
        self.timer_start_seconds = tk.Entry(
            timer_controls, width=3, justify="center", relief="solid", bd=1
        )
        self.timer_start_seconds.insert(0, initial_time[2])
        self.timer_start_seconds.pack(side="left", padx=(1, 5), ipady=3)
        tk.Button(timer_controls, text="▶ Iniciar", bg="#a6e3a1", fg="#11111b", relief="flat", command=timer_start).pack(side="left", padx=3)
        tk.Button(timer_controls, text="Ⅱ Pausar", bg="#f9e2af", fg="#11111b", relief="flat", command=timer_pause).pack(side="left", padx=3)
        tk.Button(timer_controls, text="↻ Reiniciar", bg="#89b4fa", fg="#11111b", relief="flat", command=self.reiniciar_temporizador).pack(side="left", padx=3)
        timer_settings_row = ttk.Frame(timer_box)
        timer_settings_row.pack(fill="x", padx=6, pady=(2, 4))
        self.timer_adjust_vars = {}
        self.timer_adjust_labels = {}
        for label, key, step, minimum, maximum, unit in (
            ("Monedas", "coin_seconds", 1.0, 1.0, 10.0, "s"),
            ("Follow", "follow_seconds", 60.0, 60.0, 1800.0, "min"),
            ("Likes", "like_seconds", 0.001, 0.001, 0.030, "ms"),
        ):
            cell = ttk.Frame(timer_settings_row)
            cell.pack(side="left", padx=7)
            ttk.Label(cell, text=label).pack()
            enabled_var = tk.BooleanVar(value=bool(TIMER_SETTINGS.get(key.replace("_seconds", "_enabled"), True)))
            ttk.Checkbutton(cell, text="Activar", variable=enabled_var).pack()
            if not hasattr(self, "timer_enabled_vars"):
                self.timer_enabled_vars = {}
            self.timer_enabled_vars[key] = enabled_var
            controls = ttk.Frame(cell)
            controls.pack()
            tk.Button(controls, text="−", width=2, command=lambda k=key, st=step, lo=minimum, hi=maximum: self.ajustar_tiempo_evento(k, -st, lo, hi)).pack(side="left")
            value_var = tk.StringVar()
            value_label = ttk.Label(controls, textvariable=value_var, width=8, anchor="center")
            value_label.pack(side="left", padx=3)
            tk.Button(controls, text="+", width=2, command=lambda k=key, st=step, lo=minimum, hi=maximum: self.ajustar_tiempo_evento(k, st, lo, hi)).pack(side="left")
            self.timer_adjust_vars[key] = (value_var, unit)
            self.timer_adjust_labels[key] = value_var
        self.actualizar_etiquetas_tiempos_timer()

        gift_ranges_title = ttk.Frame(timer_box)
        gift_ranges_title.pack(fill="x", padx=8, pady=(5, 2))
        ttk.Label(gift_ranges_title, text="Regalos: rangos de monedas y tiempo que suman", font=(self.fuente_actual, 9, "bold")).pack(side="left")
        tk.Button(gift_ranges_title, text="＋ Agregar rango", bg="#a6e3a1", fg="#11111b", relief="flat", command=self.agregar_rango_regalo).pack(side="right")
        self.gift_ranges_frame = ttk.Frame(timer_box)
        self.gift_ranges_frame.pack(fill="x", padx=8, pady=(2, 5))
        self.gift_range_widgets = []
        for rango in TIMER_SETTINGS.get("gift_coin_ranges", []):
            self.crear_fila_rango_regalo(rango)
        if not self.gift_range_widgets:
            self.crear_fila_rango_regalo({"min_coins": 5, "max_coins": 10, "seconds": 30})
        tk.Button(timer_box, text="Aplicar ajustes del temporizador", bg="#313244", fg="#cdd6f4", relief="flat",
                  command=self.aplicar_config_timer).pack(anchor="e", padx=8, pady=(0,5))

        self.actualizar_monitoreo_ram()
        self.actualizar_cronometro_live()
    def actualizar_url_timer_diseno(self, event=None):
        """Actualiza la URL del overlay según el diseño seleccionado."""
        if not hasattr(self, "timer_url_entry") or not hasattr(self, "timer_design_combo"):
            return
        design_ids = {
            "Clásico": "classic",
            "Neón": "neon",
            "Cósmico": "cosmic",
            "Día de Muertos": "dia_muertos",
            "Minimalista": "minimal",
            "Wapy": "catlove"
        }
        design = design_ids.get(self.timer_design_combo.get(), "classic")
        url = f"http://127.0.0.1:5000/widget/timer?design={design}"
        self.timer_url_entry.delete(0, tk.END)
        self.timer_url_entry.insert(0, url)

    def obtener_tiempo_inicial_timer(self):
        """Lee los tres campos numéricos HH:MM:SS del temporizador."""
        hours = int(self.timer_start_hours.get() or 0)
        minutes = int(self.timer_start_minutes_part.get() or 0)
        seconds = int(self.timer_start_seconds.get() or 0)
        if hours < 0 or minutes < 0 or seconds < 0:
            raise ValueError("El tiempo no puede ser negativo")
        if minutes > 59 or seconds > 59:
            raise ValueError("Minutos y segundos deben estar entre 00 y 59")
        total = hours * 3600 + minutes * 60 + seconds
        if total <= 0:
            raise ValueError("El tiempo debe ser mayor que cero")
        return total

    def reiniciar_temporizador(self):
        try:
            total_seconds = self.obtener_tiempo_inicial_timer()
        except (ValueError, AttributeError, TypeError):
            total_seconds = 10 * 60
            for campo, valor in ((self.timer_start_hours, "00"),
                                 (self.timer_start_minutes_part, "10"),
                                 (self.timer_start_seconds, "00")):
                campo.delete(0, tk.END)
                campo.insert(0, valor)
        TIMER_SETTINGS["start_minutes"] = total_seconds / 60.0
        timer_reset(total_seconds)
        self.agregar_log(
            f"⏱ Temporizador reiniciado a {formatear_tiempo_hms(total_seconds)}"
        )

    def aplicar_config_timer(self):
        values = self.obtener_config_timer()
        self.agregar_log("⏱ Ajustes del temporizador aplicados")
        return values

    def _parse_widget_color(self, value):
        """Convierte HEX/RGB/RGBA a (r, g, b, alpha 0..1)."""
        value = str(value or "").strip()
        if value.lower() == "transparent":
            return 0, 0, 0, 0.0

        m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)", value, re.I)
        if m:
            r, g, b = [max(0, min(255, int(x))) for x in m.group(1, 2, 3)]
            a = float(m.group(4)) if m.group(4) is not None else 1.0
            return r, g, b, max(0.0, min(1.0, a))

        h = value.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", h):
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0
        if len(h) == 8 and re.fullmatch(r"[0-9a-fA-F]{8}", h):
            return (
                int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16),
                int(h[6:8], 16) / 255.0
            )
        return 137, 180, 250, 1.0

    def _widget_rgba_text(self, r, g, b, a):
        return f"rgba({int(r)}, {int(g)}, {int(b)}, {a:.2f})"

    def abrir_selector_color_widget(self, variable, button, title="Selector de color"):
        """Selector visual RGBA para los colores de los widgets."""
        r, g, b, alpha = self._parse_widget_color(variable.get())
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

        win = tk.Toplevel(self.root)
        win.title(f"{title}")
        win.geometry("470x470")
        win.resizable(False, False)
        win.configure(bg="#1e1e2e")
        win.transient(self.root)
        win.grab_set()

        tk.Label(
            win, text="Selector de color RGBA",
            bg="#1e1e2e", fg="#cdd6f4",
            font=(self.fuente_actual, 13, "bold")
        ).pack(pady=(12, 2))
        tk.Label(
            win, text="Elige el color y la transparencia sin escribir HEX.",
            bg="#1e1e2e", fg="#a6adc8",
            font=(self.fuente_actual, 8)
        ).pack(pady=(0, 8))

        W, H = 400, 190
        sv = tk.Canvas(win, width=W, height=H, highlightthickness=0, bd=0)
        sv.pack(padx=15)

        hue = tk.Canvas(win, width=W, height=22, highlightthickness=0, bd=0)
        hue.pack(padx=15, pady=(8, 0))
        
        tk.Label(
        win, text='Transparencia', bg='#1e1e2e', fg='#a6adc8').pack(padx=100, pady=(10, 0))

        alpha_canvas = tk.Canvas(win, width=W, height=22, highlightthickness=0, bd=0)
        alpha_canvas.pack(padx=15, pady=(7, 0))

        # Entradas RGBA/HEX: sirven para ver el valor exacto, pero el usuario
        # ya no necesita escribir HEX para seleccionar el color.
        fields = tk.Frame(win, bg="#1e1e2e")
        fields.pack(fill="x", padx=15, pady=10)

        vars_rgb = [tk.StringVar(value=str(r)), tk.StringVar(value=str(g)),
                    tk.StringVar(value=str(b)), tk.StringVar(value=str(round(alpha * 100)))]
        labels = ["R", "G", "B", "A %"]
        entries = []

        for lab, var in zip(labels, vars_rgb):
            box = tk.Frame(fields, bg="#1e1e2e")
            box.pack(side="left", expand=True, padx=3)
            tk.Label(box, text=lab, bg="#1e1e2e", fg="#a6adc8",
                     font=(self.fuente_actual, 8, "bold")).pack()
            ent = tk.Entry(
                box, textvariable=var, width=7, justify="center",
                bg="#11111b", fg="#cdd6f4", insertbackground="white",
                relief="flat", font=(self.fuente_actual, 9)
            )
            ent.pack()
            entries.append(ent)

        hex_var = tk.StringVar(
            value=f"#{int(r):02X}{int(g):02X}{int(b):02X}"
        )
        hex_row = tk.Frame(win, bg="#1e1e2e")
        hex_row.pack(fill="x", padx=18, pady=(0, 6))
        tk.Label(hex_row, text="HEX", bg="#1e1e2e", fg="#a6adc8",
                 font=(self.fuente_actual, 8, "bold")).pack(side="left")
        hex_entry = tk.Entry(
            hex_row, textvariable=hex_var, width=12, justify="center",
            bg="#11111b", fg="#cdd6f4", insertbackground="white",
            relief="flat", font=(self.fuente_actual, 9)
        )
        hex_entry.pack(side="left", padx=8)

        preview = tk.Frame(
            hex_row, width=55, height=28, bg="#11111b",
            highlightthickness=1, highlightbackground="#585b70"
        )
        preview.pack(side="right")
        preview.pack_propagate(False)

        value_lbl = tk.Label(
            win, text="", bg="#1e1e2e", fg="#a6adc8",
            font=(self.fuente_actual, 8)
        )
        value_lbl.pack()

        updating = {"value": False}

        def clamp_int(text, default):
            try:
                return max(0, min(255, int(float(text))))
            except (TypeError, ValueError):
                return default

        def clamp_alpha(text, default):
            try:
                return max(0, min(100, int(float(text))))
            except (TypeError, ValueError):
                return default

        def draw_sv():
            sv.delete("all")
            steps_x, steps_y = 80, 38
            for ix in range(steps_x):
                sat = ix / (steps_x - 1)
                for iy in range(steps_y):
                    val = 1 - iy / (steps_y - 1)
                    rr, gg, bb = colorsys.hsv_to_rgb(h, sat, val)
                    color = "#{:02x}{:02x}{:02x}".format(
                        int(rr * 255), int(gg * 255), int(bb * 255)
                    )
                    x0 = ix * W / steps_x
                    y0 = iy * H / steps_y
                    sv.create_rectangle(
                        x0, y0, x0 + W / steps_x + 1,
                        y0 + H / steps_y + 1, fill=color, outline=color
                    )

            x = s * W
            y = (1 - v) * H
            sv.create_oval(x - 7, y - 7, x + 7, y + 7,
                           outline="white", width=2)
            sv.create_oval(x - 3, y - 3, x + 3, y + 3,
                           outline="black", width=1)

        def draw_hue():
            hue.delete("all")
            steps = 120
            for i in range(steps):
                hh = i / (steps - 1)
                rr, gg, bb = colorsys.hsv_to_rgb(hh, 1, 1)
                color = "#{:02x}{:02x}{:02x}".format(
                    int(rr * 255), int(gg * 255), int(bb * 255)
                )
                x0 = i * W / steps
                hue.create_rectangle(
                    x0, 0, x0 + W / steps + 1, 22,
                    fill=color, outline=color
                )
            x = h * W
            hue.create_rectangle(x - 3, 0, x + 3, 22,
                                 outline="white", width=2)

        def draw_alpha():
            alpha_canvas.delete("all")
            size = 16
            for ix in range(0, W, size):
                for iy in range(0, 22, size):
                    n = ((ix // size) + (iy // size)) % 2
                    c = "#d8d8d8" if n else "#9c9c9c"
                    alpha_canvas.create_rectangle(
                        ix, iy, ix + size, iy + size,
                        fill=c, outline=c
                    )

            base = "#{:02x}{:02x}{:02x}".format(int(r), int(g), int(b))
            # Segmentos con distintos niveles de transparencia sobre el tablero.
            for i in range(100):
                a = i / 99
                mixed = tuple(
                    round(220 * (1 - a) + comp * a) for comp in (r, g, b)
                )
                color = "#{:02x}{:02x}{:02x}".format(*mixed)
                x0 = i * W / 100
                alpha_canvas.create_rectangle(
                    x0, 0, x0 + W / 100 + 1, 22,
                    fill=color, outline=color
                )
            x = alpha * W
            alpha_canvas.create_rectangle(x - 3, 0, x + 3, 22,
                                          outline="white", width=2)

        def update_button_live():
            # El botón que abrió este selector refleja inmediatamente el color
            # que se está seleccionando, sin esperar a cerrar el panel.
            display = "#%02x%02x%02x" % (int(r), int(g), int(b))
            # El alpha no puede representarse directamente en un botón Tkinter;
            # se conserva en el valor RGBA y el botón muestra el RGB seleccionado.
            luminance = (int(r) * 299 + int(g) * 587 + int(b) * 114) / 1000
            fg = "#11111b" if luminance >= 150 else "#ffffff"
            rgba_value = self._widget_rgba_text(r, g, b, alpha)
            button.config(
                text=f"  {rgba_value}  ",
                bg=display,
                fg=fg,
                activebackground=display,
                activeforeground=fg
            )

        def update_fields():
            updating["value"] = True
            vars_rgb[0].set(str(int(r)))
            vars_rgb[1].set(str(int(g)))
            vars_rgb[2].set(str(int(b)))
            vars_rgb[3].set(str(int(round(alpha * 100))))
            hex_var.set(f"#{int(r):02X}{int(g):02X}{int(b):02X}")
            value_lbl.config(text=self._widget_rgba_text(r, g, b, alpha))
            display = "#%02x%02x%02x" % (int(r), int(g), int(b))
            preview.config(bg=display)
            update_button_live()
            updating["value"] = False

        def from_rgb():
            nonlocal r, g, b, h, s, v, alpha
            r = clamp_int(vars_rgb[0].get(), r)
            g = clamp_int(vars_rgb[1].get(), g)
            b = clamp_int(vars_rgb[2].get(), b)
            alpha = clamp_alpha(vars_rgb[3].get(), int(alpha * 100)) / 100
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            draw_sv()
            draw_hue()
            draw_alpha()
            update_fields()

        def from_hex(event=None):
            nonlocal r, g, b, h, s, v
            value = hex_var.get().strip().lstrip("#")
            if len(value) == 3:
                value = "".join(c * 2 for c in value)
            if len(value) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", value):
                update_fields()
                return
            r, g, b = int(value[:2], 16), int(value[2:4], 16), int(value[4:6], 16)
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            draw_sv()
            draw_hue()
            draw_alpha()
            update_fields()

        def click_sv(event):
            nonlocal s, v, r, g, b
            s = max(0.0, min(1.0, event.x / W))
            v = max(0.0, min(1.0, 1 - event.y / H))
            rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
            r, g, b = [round(x * 255) for x in (rr, gg, bb)]
            update_fields()
            draw_sv()

        def click_hue(event):
            nonlocal h, r, g, b
            h = max(0.0, min(1.0, event.x / W))
            rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
            r, g, b = [round(x * 255) for x in (rr, gg, bb)]
            update_fields()
            draw_sv()
            draw_hue()

        def click_alpha(event):
            nonlocal alpha
            alpha = max(0.0, min(1.0, event.x / W))
            update_fields()
            draw_alpha()

        sv.bind("<Button-1>", click_sv)
        sv.bind("<B1-Motion>", click_sv)
        hue.bind("<Button-1>", click_hue)
        hue.bind("<B1-Motion>", click_hue)
        alpha_canvas.bind("<Button-1>", click_alpha)
        alpha_canvas.bind("<B1-Motion>", click_alpha)
        hex_entry.bind("<Return>", from_hex)

        def save_color():
            from_rgb()
            variable.set(self._widget_rgba_text(r, g, b, alpha))
            update_button_live()
            win.destroy()

        # Al pulsar la X del panel se conserva exactamente el último color
        # seleccionado, igual que al pulsar «Aplicar color».
        win.protocol("WM_DELETE_WINDOW", save_color)

        footer = tk.Frame(win, bg="#1e1e2e")
        footer.pack(fill="x", padx=15, pady=10)
        tk.Button(
            footer, text="Cancelar", bg="#45475a", fg="#cdd6f4",
            relief="flat", command=win.destroy,
            font=(self.fuente_actual, 8, "bold")
        ).pack(side="right", padx=(5, 0))
        tk.Button(
            footer, text="✓ Aplicar color", bg="#a6e3a1", fg="#11111b",
            relief="flat", command=save_color,
            font=(self.fuente_actual, 8, "bold")
        ).pack(side="right")

        draw_sv()
        draw_hue()
        draw_alpha()
        update_fields()

    def abrir_personalizacion_widget(self, endpoint):
        """Abre el panel avanzado exclusivo del widget seleccionado."""
        cfg = self.widget_configs.get(endpoint)
        if not cfg:
            return

        nombres = {
            "topliker": "Top Likes",
            "topdonator": "Top Donadores",
            "myactions": "Mis Acciones",
            "lastfollower": "Último Follower",
            "goal": "Meta / Goal",
        }
        schemas = {
            "topliker": [
                ("Dimensiones", [
                    ("width", "Ancho", "340"), ("font_size", "Nombre (px)", "14"),
                    ("title_font_size", "Título (px)", "16"), ("avatar_size", "Avatar (px)", "52"),
                    ("gap", "Espaciado (px)", "12"), ("padding", "Padding (px)", "8"),
                ]),
                ("Apariencia", [
                    ("bg", "Fondo contenedor", "rgba(30, 30, 46, 0.9)"),
                    ("card_bg", "Fondo tarjeta", "rgba(0, 0, 0, 0.4)"),
                    ("text", "Color texto", "#cdd6f4"), ("accent", "Color acento", "#89b4fa"),
                    ("border", "Color borde", "rgba(49, 50, 68, 0.8)"),
                    ("shadow", "Color sombra", "rgba(0, 0, 0, 0.8)"),
                    ("shadow_blur", "Blur sombra", "10"), ("glow", "Brillo", "8"),
                    ("radius", "Radio tarjeta", "50"), ("card_blur", "Blur tarjeta", "4"),
                    ("border_width", "Grosor borde", "0"), ("avatar_radius", "Avatar %", "50"),
                ]),
                ("Elementos", [
                    ("heart_size", "Tamaño Del Corazon", "14"), ("crown_size", "Tamaño De La Corona", "16"),
                    ("crown_top", "Corona Posición Y", "-14"), ("rank_color", "Color posición", "#89b4fa"),
                    ("crown", "Mostrar corona (1/0)", "1"), ("show_rank", "Mostrar posición (1/0)", "0"),
                    ("show_badges", "Mostrar medallas (1/0)", "0"), ("heart_anim", "Animación corazón", "heartbeat"),
                ]),
            ],
            "topdonator": [
                ("Tamaño y texto", [
                    ("width", "Ancho del overlay (px)", "340"), ("font_size", "Nombre (px)", "14"),
                    ("title_font_size", "Título (px)", "16"), ("avatar_size", "Avatar (px)", "52"),
                    ("gap", "Espaciado (px)", "12"), ("padding", "Relleno (px)", "8"),
                ]),
                ("Apariencia", [
                    ("bg", "Fondo contenedor", "rgba(30,30,46,.9)"), ("card_bg", "Fondo tarjeta", "rgba(0,0,0,.4)"),
                    ("text", "Color del texto", "#cdd6f4"), ("accent", "Color de monedas / acento", "#ffd166"),
                    ("border", "Color del borde", "rgba(49,50,68,.8)"), ("shadow", "Color de sombra", "rgba(0,0,0,.8)"),
                    ("shadow_blur", "Desenfoque de sombra", "10"), ("glow", "Intensidad del brillo", "8"),
                    ("radius", "Radio de tarjeta", "12"), ("card_blur", "Desenfoque de fondo", "4"),
                    ("border_width", "Grosor del borde", "0"), ("avatar_radius", "Redondez del avatar (%)", "50"),
                ]),
                ("Elementos y corona", [
                    ("heart_size", "Tamaño de moneda / icono (px)", "14"), ("crown_size", "Tamaño de corona (px)", "16"),
                    ("crown_top", "Posición vertical de corona (px)", "-14"), ("rank_color", "Color de posición", "#ffd166"),
                    ("crown", "Mostrar corona del primer lugar", "1"), ("show_rank", "Mostrar número de puesto", "0"),
                    ("show_badges", "Mostrar medallas", "0"),
                ]),
            ],
            "myactions": [
                ("Tamaño y texto", [
                    ("width", "Ancho del overlay", "380"), ("avatar_size", "Avatar (px)", "100"),
                    ("name_size", "Nombre (px)", "42"), ("message_size", "Mensaje (px)", "24"),
                    ("icon_size", "Icono de acción (px)", "30"), ("avatar_radius", "Forma avatar (0-50)", "50"),
                ]),
                ("Colores y marco", [
                    ("action_bg", "Fondo (transparent por defecto)", "transparent"), ("text", "Color del mensaje", "#ffffff"),
                    ("accent", "Color del nombre y brillo", "#38d9c5"), ("avatar_border", "Color borde del avatar", "#38d9c5"),
                    ("badge_border", "Color borde del icono", "#38d9c5"), ("frame_color", "Color marco exterior", "#38d9c5"),
                    ("secondary_frame_color", "Color aro secundario", "rgba(220,190,120,.8)"),
                    ("avatar_border_width", "Grosor borde avatar", "3"), ("frame_width", "Grosor marco exterior", "2"),
                    ("shadow", "Color sombra", "rgba(0,0,0,.85)"),
                    ("shadow_blur", "Blur sombra", "10"), ("glow", "Brillo", "12"),
                ]),
                ("Animación", [
                    ("particle_count", "Cantidad de partículas (0-40)", "14"),
                    ("particle_speed", "Velocidad partículas (0.25-3)", "1.0"),
                    ("action_duration", "Duración acción (ms)", "5000"),
                ]),
            ],
            "lastfollower": [
                ("Tamaño", [
                    ("width", "Ancho", "340"), ("font_size", "Texto (px)", "14"),
                    ("title_font_size", "Título (px)", "16"),
                ]),
                ("Colores", [
                    ("bg", "Fondo", "rgba(30,30,46,.9)"), ("card_bg", "Fondo tarjeta", "rgba(0,0,0,.4)"),
                    ("text", "Color texto", "#cdd6f4"), ("accent", "Color acento", "#89b4fa"),
                    ("border", "Borde", "rgba(49,50,68,.8)"), ("shadow", "Sombra", "rgba(0,0,0,.8)"),
                ]),
            ],
            "goal": [
                ("Barra de meta", [
                    ("width", "Ancho", "1460"), ("track", "Color fondo barra", "#ffffff"),
                    ("fill", "Color progreso", "#16d9d2"), ("percent", "Color porcentaje", "#238f8b"),
                    ("pct_size", "Porcentaje (px)", "30"), ("sub_size", "Texto meta (px)", "22"),
                ]),
                ("Efectos", [
                    ("shadow", "Sombra", "transparent"), ("glow", "Brillo", "0"),
                ]),
            ],
        }
        schema = schemas.get(endpoint, schemas["lastfollower"])
        defaults_now = {key: default for _, fields in schema for key, _, default in fields}
        saved = dict(cfg.get("custom", {}) or {})

        win = tk.Toplevel(self.root)
        win.title(f"⚙ Personalización avanzada — {nombres.get(endpoint, endpoint)}")
        win.geometry("680x760")
        win.minsize(560, 600)
        win.configure(bg="#1e1e2e")
        win.transient(self.root)
        win.grab_set()

        header = tk.Frame(win, bg="#1e1e2e")
        header.pack(fill="x", padx=14, pady=(12, 5))
        tk.Label(
            header, text=f"⚙ {nombres.get(endpoint, endpoint)}",
            bg="#1e1e2e", fg="#cdd6f4",
            font=(self.fuente_actual, 14, "bold")
        ).pack(side="left")
        tk.Label(
            header, text="Ajustes independientes del resto de widgets",
            bg="#1e1e2e", fg="#a6adc8",
            font=(self.fuente_actual, 8)
        ).pack(side="left", padx=12)

        body = ttk.Frame(win)
        body.pack(fill="both", expand=True, padx=10, pady=5)

        canvas = tk.Canvas(body, bg="#1e1e2e", highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw", width=620)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        vars_map = {}
        # Estos parámetros se seleccionan con el panel visual RGBA.
        color_keys = {
            "bg", "card_bg", "text", "accent", "border", "shadow",
            "rank_color", "action_bg", "track", "fill", "percent",
            "avatar_border", "badge_border", "frame_color", "secondary_frame_color"
        }

        def actualizar_boton_color(button, value):
            rr, gg, bb, aa = self._parse_widget_color(value)
            display = "#%02x%02x%02x" % (rr, gg, bb)
            button.config(
                text=f"  {value}  ",
                bg=display,
                activebackground=display
            )

        for section_name, fields in schema:
            lf = ttk.LabelFrame(inner, text=f" {section_name} ")
            lf.pack(fill="x", padx=4, pady=5)
            for key, label, default in fields:
                row = ttk.Frame(lf)
                row.pack(fill="x", padx=8, pady=3)
                ttk.Label(row, text=label, width=25).pack(side="left")
                current = saved.get(key, defaults_now.get(key, default))

                if key in ( "crown", "show_rank", "show_badges"):
                    var = tk.BooleanVar(value=str(current) in ("1", "True", "true"))
                    ttk.Checkbutton(row, text="Activado", variable=var).pack(side="left")
                elif key == "heart_anim":
                    var = tk.StringVar(value=str(current))
                    combo = ttk.Combobox(
                        row, textvariable=var,
                        values=["heartbeat", "pop"], state="readonly", width=18
                    )
                    combo.pack(side="left")
                elif key in color_keys:
                    var = tk.StringVar(value=str(current))
                    rr, gg, bb, aa = self._parse_widget_color(current)
                    display = "#%02x%02x%02x" % (rr, gg, bb)
                    btn_color = tk.Button(
                        row,
                        text=f"  {current}  ",
                        bg=display,
                        fg="#11111b" if (rr + gg + bb) > 420 else "#ffffff",
                        activebackground=display,
                        relief="flat",
                        font=(self.fuente_actual, 8, "bold"),
                        cursor="hand2",
                        command=lambda v=var, b_ref=None, lbl=label: None
                    )
                    # Se asigna después de crear el botón para evitar referencias
                    # incorrectas dentro del lambda.
                    btn_color.config(
                        command=lambda v=var, b=btn_color, lbl=label:
                            self.abrir_selector_color_widget(v, b, lbl)
                    )
                    btn_color.pack(side="left", fill="x", expand=True)
                else:
                    var = tk.StringVar(value=str(current))
                    ent = tk.Entry(
                        row, textvariable=var, bg="#11111b", fg="#cdd6f4",
                        insertbackground="white", relief="flat",
                        font=(self.fuente_actual, 8)
                    )
                    ent.pack(side="left", fill="x", expand=True)

                vars_map[key] = var

        help_lbl = tk.Label(
            inner,
            text="Los cambios se aplican automáticamente y actualizan la URL. Los parámetros que no correspondan al diseño seleccionado se conservan para cuando vuelvas a usarlo.",
            bg="#1e1e2e", fg="#a6adc1", justify="left", wraplength=600,
            font=(self.fuente_actual, 8)
        )
        help_lbl.pack(fill="x", padx=8, pady=5)

        footer = tk.Frame(win, bg="#1e1e2e")
        footer.pack(fill="x", padx=12, pady=10)

        def aplicar_en_vivo():
            custom = {"enabled": True}
            for key, var in vars_map.items():
                value = var.get()
                if isinstance(var, tk.BooleanVar):
                    value = "1" if var.get() else "0"
                custom[key] = str(value)
            cfg["custom"] = custom
            cfg["custom_state"].set("✓ Personalización")
            self.programar_actualizacion_urls_widgets(endpoint)

        # Los controles de texto, combos y casillas actualizan la URL al instante.
        for variable in vars_map.values():
            variable.trace_add("write", lambda *_args: aplicar_en_vivo())

        def reset():
            cfg["custom"] = {}
            cfg["custom_state"].set("✓ Personalización")
            self.programar_actualizacion_urls_widgets(endpoint)
            win.destroy()

        tk.Button(
            footer, text="Restablecer valores", bg="#f38ba8", fg="#11111b",
            relief="flat", command=reset, font=(self.fuente_actual, 8, "bold")
        ).pack(side="left")
        tk.Button(
            footer, text="Cancelar", bg="#45475a", fg="#cdd6f4",
            relief="flat", command=win.destroy, font=(self.fuente_actual, 8, "bold")
        ).pack(side="right", padx=(5, 0))
        tk.Button(
            footer, text="Listo", bg="#a6e3a1", fg="#11111b",
            relief="flat", command=win.destroy, font=(self.fuente_actual, 8, "bold")
        ).pack(side="right")

    def programar_actualizacion_urls_widgets(self, endpoint=None):
        """Agrupa cambios rápidos y regenera las URLs sin bloquear Tkinter."""
        try:
            pendientes = getattr(self, "_widget_url_after_ids", {})
            if endpoint in pendientes:
                try:
                    self.root.after_cancel(pendientes[endpoint])
                except Exception:
                    pass
            pendientes[endpoint] = self.root.after(
                180, lambda: self.actualizar_urls_widgets()
            )
            self._widget_url_after_ids = pendientes
        except Exception:
            self.actualizar_urls_widgets()

    def actualizar_urls_widgets(self):
        """Regenera las URLs usando únicamente los ajustes propios de cada widget."""
        widget_defaults = {
            "topliker": {
                "bg": "rgba(30, 30, 46, 0.9)", "card_bg": "rgba(0, 0, 0, 0.4)",
                "text": "#cdd6f4", "accent": "#89b4fa",
                "border": "rgba(49, 50, 68, 0.8)", "shadow": "rgba(0, 0, 0, 0.8)",
                "font": self.fuente_actual, "font_size": "14", "title_font_size": "16",
                "avatar_size": "52", "gap": "12", "padding": "8", "width": "340",
                "shadow_blur": "10", "glow": "8", "radius": "50", "card_blur": "4",
                "border_width": "0", "avatar_radius": "50", "heart_size": "14",
                "crown_size": "16", "crown_top": "-14", "rank_color": "#89b4fa",
                "crown": "1", "show_rank": "0", "show_badges": "0", "heart_anim": "heartbeat",
                "action_bg": "transparent", "name_size": "42", "message_size": "24",
                "track": "#ffffff", "fill": "#16d9d2", "percent": "#238f8b",
                "pct_size": "30", "sub_size": "22"
            },
            "topdonator": {
                "bg": "rgba(30, 30, 46, 0.9)", "card_bg": "rgba(0, 0, 0, 0.4)",
                "text": "#cdd6f4", "accent": "#ffd166",
                "border": "rgba(49, 50, 68, 0.8)", "shadow": "rgba(0, 0, 0, 0.8)",
                "font": self.fuente_actual, "font_size": "14", "title_font_size": "16",
                "avatar_size": "52", "gap": "12", "padding": "8", "width": "340",
                "shadow_blur": "10", "glow": "8", "radius": "50", "card_blur": "4",
                "border_width": "0", "avatar_radius": "50", "heart_size": "14",
                "crown_size": "16", "crown_top": "-14", "rank_color": "#ffd166",
                "crown": "1", "show_rank": "0", "show_badges": "0", "heart_anim": "heartbeat",
                "action_bg": "transparent", "name_size": "42", "message_size": "24",
                "track": "#ffffff", "fill": "#ffd166", "percent": "#d89b00",
                "pct_size": "30", "sub_size": "22"
            },
            "myactions": {
                "bg": "transparent", "card_bg": "transparent", "text": "#ffffff",
                "accent": "#38d9c5", "border": "transparent", "shadow": "rgba(0,0,0,.85)",
                "font": self.fuente_actual, "width": "380", "avatar_size": "100",
                "name_size": "42", "message_size": "24", "shadow_blur": "10", "glow": "12",
                "action_bg": "transparent", "icon_size": "30", "avatar_radius": "50",
                "avatar_border": "#38d9c5", "avatar_border_width": "3", "frame_color": "#38d9c5",
                "secondary_frame_color": "rgba(220,190,120,.8)", "frame_width": "2", "badge_border": "#38d9c5",
                "particle_count": "14", "particle_speed": "1.0", "action_duration": "5000"
            },
            "lastfollower": {
                "bg": "rgba(30,30,46,.9)", "card_bg": "rgba(0,0,0,.4)",
                "text": "#cdd6f4", "accent": "#89b4fa",
                "border": "rgba(49,50,68,.8)", "shadow": "rgba(0,0,0,.8)",
                "font": self.fuente_actual, "width": "340", "font_size": "14",
                "title_font_size": "16", "avatar_size": "52", "gap": "12", "padding": "8",
                "shadow_blur": "10", "glow": "8"
            },
            "goal": {
                "bg": "transparent", "card_bg": "transparent", "text": "#ffffff",
                "accent": "#7b3f91", "border": "transparent", "shadow": "transparent",
                "font": self.fuente_actual, "width": "1460", "track": "#ffffff",
                "fill": "#16d9d2", "percent": "#238f8b", "pct_size": "30", "sub_size": "22",
                "glow": "0"
            },
        }

        for endpoint, cfg in self.widget_configs.items():
            title_val = cfg["title_entry"].get().strip()
            design_label = cfg["design_combo"].get().strip()
            design_val = cfg.get("design_values", {}).get(design_label, design_label)
            max_entry = cfg.get("max_entry")
            max_val = max_entry.get().strip() if max_entry is not None else None

            defaults = widget_defaults.get(endpoint, {})
            custom = cfg.get("custom", {}) or {}

            def val(key, fallback=None):
                return custom.get(key, defaults.get(key, fallback))

            def q(value):
                return urllib.parse.quote(str(value))

            query = {
                "bg": val("bg", "transparent"),
                "card_bg": val("card_bg", "transparent"),
                "text": val("text", "#ffffff"),
                "accent": val("accent", "#89b4fa"),
                "border": val("border", "transparent"),
                "shadow": val("shadow", "transparent"),
                "font": val("font", self.fuente_actual),
                "title": title_val,
                "design": design_val,
                "font_size": val("font_size", "14"),
                "title_font_size": val("title_font_size", "16"),
                "avatar_size": val("avatar_size", "52"),
                "gap": val("gap", "12"),
                "padding": val("padding", "8"),
                "width": val("width", "340"),
                "shadow_blur": val("shadow_blur", "10"),
                "glow": val("glow", "8"),
                "radius": val("radius", "50"),
                "card_blur": val("card_blur", "4"),
                "border_width": val("border_width", "0"),
                "avatar_radius": val("avatar_radius", "50"),
                "heart_size": val("heart_size", "14"),
                "crown_size": val("crown_size", "16"),
                "crown_top": val("crown_top", "-14"),
                "rank_color": val("rank_color", "#89b4fa"),
                "crown": val("crown", "1"),
                "show_rank": val("show_rank", "0"),
                "show_badges": val("show_badges", "0"),
                "heart_anim": val("heart_anim", "heartbeat"),
                "action_bg": val("action_bg", "transparent"),
                "name_size": val("name_size", "42"),
                "message_size": val("message_size", "24"),
                "icon_size": val("icon_size", "30"),
                "avatar_radius": val("avatar_radius", "50"),
                "avatar_border": val("avatar_border", val("accent", "#38d9c5")),
                "avatar_border_width": val("avatar_border_width", "3"),
                "frame_color": val("frame_color", val("accent", "#38d9c5")),
                "secondary_frame_color": val("secondary_frame_color", "rgba(220,190,120,.8)"),
                "frame_width": val("frame_width", "2"),
                "badge_border": val("badge_border", val("accent", "#38d9c5")),
                "particle_count": val("particle_count", "14"),
                "particle_speed": val("particle_speed", "1.0"),
                "action_duration": val("action_duration", "5000")
            }

            if endpoint in ("topliker", "topdonator"):
                query["max"] = max_val if max_val else "5"

            if endpoint == "goal":
                target_entry = cfg.get("target_entry")
                try:
                    goal_target = max(1, int(target_entry.get().strip())) if target_entry is not None else int(config.get("meta_follows", 100))
                except (TypeError, ValueError):
                    goal_target = max(1, int(config.get("meta_follows", 100) or 100))
                    if target_entry is not None:
                        target_entry.delete(0, tk.END)
                        target_entry.insert(0, str(goal_target))
                query.update({
                    "goal": "follows",
                    "target": goal_target,
                    "goal_width": val("width", "1460"),
                    "track": val("track", "#ffffff"),
                    "fill": val("fill", "#16d9d2"),
                    "frame": "transparent",
                    "label_bg": "transparent",
                    "percent": val("percent", "#238f8b"),
                    "pct_size": val("pct_size", "30"),
                    "sub_size": val("sub_size", "22"),
                })

            query_str = "?" + "&".join(f"{key}={q(value)}" for key, value in query.items())
            full_url = f"http://127.0.0.1:5000/widget/{endpoint}{query_str}"

            cfg["url_entry"].delete(0, tk.END)
            cfg["url_entry"].insert(0, full_url)

    def abrir_vista_previa_widget(self, url):
        """Abre una previsualización local con datos ficticios, sin conexión a TikTok."""
        try:
            if not url or not url.startswith("http://127.0.0.1:5000/widget/"):
                self.actualizar_urls_widgets()
                return
            preview_url = url + ("&" if "?" in url else "?") + "preview=1"
            webbrowser.open(preview_url)
            self.agregar_log("Vista previa del overlay abierta con datos de ejemplo (sin conectar a TikTok).")
        except Exception as exc:
            self.agregar_log(f"No se pudo abrir la vista previa: {exc}")

    def copiar_al_portapapeles(self, texto):
        self.root.clipboard_clear()
        self.root.clipboard_append(texto)
        self.agregar_log(f"✍URL copiada al portapapeles")


    def aplicar_nueva_fuente(self):
        nueva_fuente = self.combo_fuente.get()
        self.fuente_actual = nueva_fuente
        style = ttk.Style()
        style.configure('TLabelframe.Label', font=(nueva_fuente, 9, 'bold'))
        style.configure('TLabel', font=(nueva_fuente, 9))
        style.configure('TCheckbutton', font=(nueva_fuente, 9))
        self.log_box.config(font=(nueva_fuente, 9))
        self.lbl_estado.config(font=(nueva_fuente, 10, 'bold'))
        self.lbl_tiempo_live.config(font=(nueva_fuente, 10, 'bold'))
        
    def obtener_meta_likes_general(self):
        try:
            val = int(self.entry_meta_likes_general.get().strip())
            return val if val > 0 else 100
        except ValueError:
            return 100
    def obtener_meta_likes_persona(self):
        try:
            val = int(self.entry_meta_likes_persona.get().strip())
            return val if val > 0 else 50
        except ValueError:
            return 50
    def obtener_nivel_minimo_sub(self):
        try:
            return int(self.entry_nivel_sub.get().strip())
        except ValueError:
            return 1
    def obtener_usuarios_lista_blanca(self):
        raw_text = self.entry_lista.get()
        return {u.strip().lower().replace('@', '') for u in raw_text.split(',') if u.strip()}
    def obtener_palabras_censuradas(self):
        raw_text = self.entry_censura.get()
        return [p.strip().lower() for p in raw_text.split(',') if p.strip()]
    def obtener_diccionario_reemplazos(self):
        raw_text = self.entry_reemplazos.get()
        diccionario = {}
        items = raw_text.split(',')
        for item in items:
            if ':' in item:
                clave, valor = item.split(':', 1)
                if clave.strip():
                    diccionario[clave.strip().lower()] = valor.strip()
        return diccionario
    def actualizar_monitoreo_ram(self):
        try:
            ram_bytes = self.proceso_actual.memory_info().rss
            ram_mb = ram_bytes / 1048576
            self.lbl_ram.config(text=f'RAM: {ram_mb:.1f} MB')
        except Exception:
            pass
        self.root.after(2000, self.actualizar_monitoreo_ram)
    def actualizar_cronometro_live(self):
        if self.conectado and self.tiempo_conexion_inicio:
            transcurrido = int(time.time() - self.tiempo_conexion_inicio)
            horas = transcurrido // 3600
            minutos = transcurrido % 3600 // 60
            segundos = transcurrido % 60
            str_tiempo = f'{horas:02d}:{minutos:02d}:{segundos:02d}'
            self.lbl_tiempo_live.config(text=f'Live activo: {str_tiempo}', fg='#89b4fa')
        else:
            self.lbl_tiempo_live.config(text='Live activo: 00:00:00', fg='#6c7086')
        self.root.after(1000, self.actualizar_cronometro_live)
    def actualizar_metricas_ui(self):
        def _actualizar():
            self.lbl_stat_chat.config(text=str(STATS['comentarios']))
            self.lbl_stat_gifts.config(text=str(STATS['regalos']))
            self.lbl_stat_follows.config(text=str(STATS['follows']))
            self.lbl_stat_likes.config(text=str(STATS['likes_totales']))
            self.lbl_stat_viewers.config(text=str(STATS.get('viewers', 0)))
            self.lbl_stat_activity.config(text=str(int(STATS.get('comentarios', 0)) + int(STATS.get('regalos', 0)) + int(STATS.get('follows', 0))))
            conectado = bool(getattr(self, 'conectado', False))
            self.lbl_stats_status.config(
                text='● CONECTADO' if conectado else '● DESCONECTADO',
                fg='#a6e3a1' if conectado else '#6c7086')
            self.lbl_stats_note.config(
                text='Live conectado · métricas recibidas en tiempo real'
                if conectado else
                'Desconectado · se conservan los últimos contadores recibidos')
        self.root.after(0, _actualizar)
    def actualizar_audio_cache_evento(self, event=None):
        actualizar_audio_config_cache(self)

    def cambiar_volumen(self, val):
        actualizar_audio_config_cache(self)

    def cambiar_volumen_alertas(self, val):
        actualizar_audio_config_cache(self)

    def conmutar_pausa(self):
        self.audio_pausado = not self.audio_pausado
        if self.audio_pausado:
            self.btn_pausa.config(text='Reanudar TTS', bg='#a6e3a1')
            self.agregar_log('၊၊||၊ BOTCHAT PAUSADO')
        else:
            self.btn_pausa.config(text='Pausar TTS', bg='#f9e2af')
            self.agregar_log('၊၊||၊ BOTCHAT REANUDADO')
    def probar_audio(self):
        enviar_a_voz('Prueba de sonido en proceso', forzar=True)
        url = self.entry_url_like_general.get().strip()
        reproducir_sonido_url(url)
    def vaciar_cola(self):
        with cola_mensajes.mutex:
            cola_mensajes.queue.clear()
        self.agregar_log('⌦ Cola de mensajes limpiada')
        self.root.after(0, lambda: self.lbl_cola.config(text='En cola: 0/50'))
    def actualizar_estado(self, texto, color):
        self.root.after(0, lambda: self.lbl_estado.config(text=f'Estado: {texto}', fg=color))
    def agregar_log(self, mensaje):
        def _write():
            self.log_box.insert(tk.END, f'{mensaje}\n')
            self.log_box.see(tk.END)
            self.lbl_cola.config(text=f'En cola: {cola_mensajes.qsize()}/50')
        self.root.after(0, _write)
    def limpiar_cuadro_log(self):
        self.log_box.delete('1.0', tk.END)
    def exportar_log(self):
        # ***<module>.PanelControl.exportar_log: Failure: Different control flow
        contenido = self.log_box.get('1.0', tk.END).strip()
        if not contenido:
            self.agregar_log('ⓘ No hay registros para aguardar.')
            return
        else:
            filepath = filedialog.asksaveasfilename(defaultextension='.txt', filetypes=[('Archivos de texto', '*.txt'), ('Todos los archivos', '*.*')], title='Guardar Registro de Chat')
            if filepath:
                pass
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(contenido)
            self.agregar_log(f'⎙ Registro guardado en: {filepath}')
        except Exception as e:
            self.agregar_log(f'[Error Guardado]: {e}')
    def alternar_conexion(self):
        if not self.conectado:
            usuario = self.entry_user.get().strip()
            # TikTok acepta el unique_id sin @; eliminamos espacios internos/finales
            # para evitar fallos cuando el usuario viene pegado desde otro sitio.
            usuario = re.sub(r"\\s+", "", usuario).lstrip("@")
            if not usuario:
                self.agregar_log('[ALERTA] Ingresa un usuario válido')
                return

            self.entry_user.delete(0, tk.END)
            self.entry_user.insert(0, '@' + usuario)
            self.tiktok_stop_requested = False
            self.tiktok_connection_id += 1
            self.btn_conectar.config(text='Desconectar', bg='#f38ba8')
            self.entry_user.config(state='disabled')
            threading.Thread(
                target=iniciar_tiktok,
                args=(usuario, self.tiktok_connection_id),
                daemon=True
            ).start()
        else:
            self.tiktok_stop_requested = True
            self.tiktok_connection_id += 1
            self.conectado = False
            self.tiempo_conexion_inicio = None

            client = self.client_tiktok
            self.client_tiktok = None
            if client:
                try:
                    client.stop()
                except Exception:
                    pass

            self.vaciar_cola()
            self.btn_conectar.config(text='Conectar Live', bg='#a6e3a1')
            self.entry_user.config(state='normal')
            self.actualizar_estado('Desconectado', '#f38ba8')
            self.agregar_log('ⓘ Conexión finalizada')

    def cargar_alertas_regalos_personalizadas(self):
        guardadas=config.get('alertas_regalos_personalizadas',[]) or []
        if not isinstance(guardadas,list): guardadas=[]
        for alerta in guardadas:
            if isinstance(alerta,dict): self.agregar_alerta_regalo(alerta.get('regalo',''),alerta.get('sonido',''),alerta.get('activar',True))

    def agregar_alerta_regalo(self, regalo='', sonido='', activar=True):
        fila=ttk.Frame(self.frame_regalos_personalizados); fila.pack(fill='x',pady=2)
        activa_var=tk.BooleanVar(value=bool(activar)); ttk.Checkbutton(fila,text='ON',variable=activa_var).pack(side='left',padx=(0,4))
        nombres=[x['name'] for x in getattr(self,'catalogo_regalos',[])];
        if regalo and regalo not in nombres: nombres.append(regalo)
        combo=SelectorRegaloGrafico(fila, self, regalo or (nombres[0] if nombres else '')); combo.pack(side='left',padx=2)
        entry=tk.Entry(fila,bg='#11111b',fg='#cdd6f4',insertbackground='white',font=(self.fuente_actual,8),relief='flat'); entry.insert(0,sonido); entry.pack(side='left',fill='x',expand=True,padx=4)
        tk.Button(fila,text='Subir Local',width=3,bg='#89b4fa',fg='#11111b',relief='flat',
                  font=(self.fuente_actual,8,'bold'),command=lambda e=entry: seleccionar_audio_local(e)).pack(side='left',padx=2)
        tk.Button(fila,text='▶',width=3,bg='#89b4fa',fg='#11111b',relief='flat',
                  font=(self.fuente_actual,8,'bold'),command=lambda e=entry: reproducir_sonido_url(e.get().strip())).pack(side='left',padx=2)
        registro={'frame':fila,'activar_var':activa_var,'combo':combo,'entry':entry}
        def eliminar():
            fila.destroy()
            try: self.alertas_regalos_personalizadas.remove(registro)
            except ValueError: pass
        tk.Button(fila,text='✕',width=3,bg='#f38ba8',fg='#11111b',relief='flat',font=(self.fuente_actual,8,'bold'),command=eliminar).pack(side='left',padx=2)
        self.alertas_regalos_personalizadas.append(registro)

    def actualizar_catalogo_regalos(self,catalogo):
        if not catalogo:
            self.agregar_log('⚠ TikTok no devolvió regalos en este momento.')
            return
        self.catalogo_regalos = catalogo
        nombres = sorted({x['name'] for x in catalogo if x.get('name')}, key=str.casefold)
        for registro in getattr(self, 'alertas_regalos_personalizadas', []):
            actual = registro['combo'].get().strip()
            valores = list(nombres)
            if actual and actual not in valores:
                valores.append(actual)
            registro['combo']['values'] = valores
        try:
            self.lbl_catalogo_regalos.config(text=f' {len(nombres)} regalos disponibles')
        except Exception:
            pass
        self.agregar_log(f'⟳Catálogo de regalos actualizado: {len(nombres)} regalos disponibles.')

    def actualizar_catalogo_desde_tiktok(self):
        """Descarga el catálogo completo de regalos sin bloquear la interfaz."""
        client = getattr(self, 'client_tiktok', None)
        if client is None:
            # Sin Live conectado usamos el catálogo inicial local.
            # Al conectar, TikTokLive lo reemplaza/actualiza con el catálogo real disponible.
            self.actualizar_catalogo_regalos(catalogo_regalos_inicial())
            self.agregar_log('Catálogo inicial cargado sin conectar al Live.')
            return

        def trabajador():
            try:
                loop = getattr(client, '_asyncio_loop', None)
                web_client = getattr(client, 'web', None)
                metodo = getattr(web_client, 'fetch_gift_list', None) if web_client else None
                catalogo = None

                if loop is not None and metodo is not None:
                    import asyncio as _asyncio
                    future = _asyncio.run_coroutine_threadsafe(metodo(), loop)
                    datos = future.result(timeout=15)

                    class Caja:
                        pass
                    caja = Caja()
                    caja.gift_info = datos
                    catalogo = extraer_catalogo_regalos_tiktok(caja)

                if not catalogo:
                    catalogo = extraer_catalogo_regalos_tiktok(client)

                self.root.after(0, lambda c=catalogo: self.actualizar_catalogo_regalos(c))
            except Exception as e:
                self.root.after(0, lambda err=e: self.agregar_log(f'⚠ Error al actualizar catálogo: {err}'))

        threading.Thread(target=trabajador, daemon=True).start()

    def programar_actualizacion_regalos(self):
        """Actualiza periódicamente el catálogo para detectar regalos nuevos."""
        try:
            if getattr(self, 'conectado', False) and getattr(self, 'client_tiktok', None):
                self.actualizar_catalogo_desde_tiktok()
        except Exception:
            pass
        try:
            self._timer_regalos = self.root.after(300000, self.programar_actualizacion_regalos)
        except Exception:
            pass

    def obtener_sonido_alerta_regalo(self,nombre_regalo):
        objetivo=nombre_regalo_normalizado(nombre_regalo)
        for registro in getattr(self,'alertas_regalos_personalizadas',[]):
            try:
                if registro['activar_var'].get() and nombre_regalo_normalizado(registro['combo'].get())==objetivo: return registro['entry'].get().strip()
            except Exception: pass
        return ''

    def obtener_datos_emote(self, emote):
        """Obtiene image.url_list[0] y emote_id del emote."""
        url, emote_id = '', ''
        try:
            image = getattr(emote, 'image', None)
            urls = getattr(image, 'url_list', None)
            if isinstance(urls, (list, tuple)) and urls:
                url = str(urls[0] or '').strip()
            elif isinstance(urls, str):
                url = urls.strip()
        except Exception: pass
        try: emote_id = str(getattr(emote, 'emote_id', '') or '').strip()
        except Exception: pass
        try:
            data = getattr(emote, '__dict__', {}) or {}
            if isinstance(data, dict):
                if not url and isinstance(data.get('image'), dict):
                    urls = data['image'].get('url_list') or data['image'].get('urlList') or []
                    if isinstance(urls, (list, tuple)) and urls: url = str(urls[0] or '').strip()
                if not emote_id: emote_id = str(data.get('emote_id') or data.get('emoteId') or '').strip()
        except Exception: pass
        return url, emote_id

    def registrar_emote_catalogo(self, emote):
        url, emote_id = self.obtener_datos_emote(emote)
        clave = url or emote_id
        if not clave: return None
        for item in self.catalogo_emotes_personalizados:
            if item.get('key') == clave: return item
        item = {'key': clave, 'id': emote_id, 'url': url, 'name': f'Emote {emote_id}' if emote_id else 'Emote personalizado'}
        self.catalogo_emotes_personalizados.append(item)
        self.actualizar_catalogo_emotes()
        return item

    def actualizar_catalogo_emotes(self):
        nombres = sorted({x['name'] for x in getattr(self,'catalogo_emotes_personalizados',[]) if x.get('name')}, key=str.casefold)
        for r in getattr(self,'alertas_emotes_personalizadas',[]):
            actual=r['combo'].get().strip(); valores=list(nombres)
            if actual and actual not in valores: valores.append(actual)
            r['combo']['values']=valores
        try: self.lbl_catalogo_emotes.config(text=f' {len(nombres)} emotes detectados' if nombres else ' Esperando emotes del Live...')
        except Exception: pass

    def cargar_alertas_emotes_personalizadas(self):
        guardadas=config.get('alertas_emotes_personalizadas',[]) or []
        if not isinstance(guardadas,list): guardadas=[]
        for a in guardadas:
            if isinstance(a,dict):
                self.agregar_alerta_emote(
                    a.get('emote',''),
                    a.get('url',''),
                    a.get('emote_id',''),
                    a.get('activar',True),
                    a.get('nombre','')
                )

    def agregar_alerta_emote(self, emote='', url='', emote_id='', activar=True, nombre=''):
        fila=ttk.Frame(self.frame_emotes_personalizados); fila.pack(fill='x',pady=2)
        activa_var=tk.BooleanVar(value=bool(activar))
        ttk.Checkbutton(fila,text='ON',variable=activa_var).pack(side='left',padx=(0,4))

        nombres=[x['name'] for x in getattr(self,'catalogo_emotes_personalizados',[]) if x.get('name')]
        if emote and emote not in nombres: nombres.append(emote)
        registro_ref = {}
        def sticker_seleccionado(item):
            registro_ref['url'] = str(item.get('url') or '')
            registro_ref['emote_id'] = str(item.get('id') or '')
        combo=SelectorStickerGrafico(
            fila, self, emote or (nombres[0] if nombres else ''),
            on_select=sticker_seleccionado
        )
        combo.pack(side='left',padx=2)

        # Nombre personalizado que verá el usuario en la configuración.
        entry_nombre=tk.Entry(
            fila,bg='#11111b',fg='#cdd6f4',insertbackground='white',
            font=(self.fuente_actual,8),relief='flat',width=16
        )
        entry_nombre.insert(0,nombre)
        entry_nombre.pack(side='left',padx=4)

        entry=tk.Entry(
            fila,bg='#11111b',fg='#cdd6f4',insertbackground='white',
            font=(self.fuente_actual,8),relief='flat'
        )
        entry.insert(0,url)
        entry.pack(side='left',fill='x',expand=True,padx=4)

        tk.Button(
            fila,text='Subir Local',width=3,bg='#89b4fa',fg='#11111b',relief='flat',
            font=(self.fuente_actual,8,'bold'),
            command=lambda e=entry: seleccionar_audio_local(e)
        ).pack(side='left',padx=2)
        tk.Button(
            fila,text='▶',width=3,bg='#89b4fa',fg='#11111b',relief='flat',
            font=(self.fuente_actual,8,'bold'),
            command=lambda e=entry: reproducir_sonido_url(e.get().strip())
        ).pack(side='left',padx=2)

        registro={
            'frame':fila,
            'activar_var':activa_var,
            'combo':combo,
            'nombre':entry_nombre,
            'entry':entry,
            'url':url,
            'emote_id':emote_id
        }
        registro_ref.update(registro)

        def eliminar():
            fila.destroy()
            try: self.alertas_emotes_personalizadas.remove(registro)
            except ValueError: pass

        tk.Button(
            fila,text='✕',width=3,bg='#f38ba8',fg='#11111b',relief='flat',
            font=(self.fuente_actual,8,'bold'),command=eliminar
        ).pack(side='left',padx=2)
        self.alertas_emotes_personalizadas.append(registro)

    def obtener_alerta_emote(self, emote):
        url, emote_id = self.obtener_datos_emote(emote)
        url=str(url or '').strip()
        emote_id=str(emote_id or '').strip()
        for r in getattr(self,'alertas_emotes_personalizadas',[]):
            try:
                if not r['activar_var'].get(): continue

                # Primero comparamos directamente los datos guardados del emote.
                guardado_id=str(r.get('emote_id') or '').strip()
                guardado_url=str(r.get('url') or '').strip()
                if guardado_id and emote_id and guardado_id == emote_id:
                    return r['entry'].get().strip()
                if guardado_url and url and guardado_url == url:
                    return r['entry'].get().strip()

                # Compatibilidad con emotes descubiertos durante el Live.
                seleccionado=r['combo'].get().strip()
                item=next((x for x in self.catalogo_emotes_personalizados if x.get('name')==seleccionado),None)
                if item:
                    item_id=str(item.get('id') or '').strip()
                    item_url=str(item.get('url') or '').strip()
                    if (item_id and emote_id and item_id == emote_id) or (item_url and url and item_url == url):
                        return r['entry'].get().strip()
            except Exception: pass
        return ''

    def ajustar_tiempo_evento(self, key, delta, minimum, maximum):
        actual = float(TIMER_SETTINGS.get(key, minimum))
        nuevo = max(minimum, min(maximum, actual + delta))
        # Evita residuos de punto flotante en los ajustes de milisegundos.
        TIMER_SETTINGS[key] = round(nuevo, 6)
        self.actualizar_etiquetas_tiempos_timer()

    def actualizar_etiquetas_tiempos_timer(self):
        for key, (variable, unit) in getattr(self, "timer_adjust_vars", {}).items():
            value = float(TIMER_SETTINGS.get(key, 0))
            if key == "follow_seconds":
                shown = f"{int(round(value / 60))} min"
            elif key == "like_seconds":
                shown = f"{int(round(value * 1000))} ms"
            else:
                shown = f"{int(round(value))} s"
            variable.set(shown)

    def crear_fila_rango_regalo(self, rango=None):
        rango = rango or {"min_coins": 1, "max_coins": 1, "seconds": 1}
        fila = ttk.Frame(self.gift_ranges_frame)
        fila.pack(fill="x", pady=2)
        activa_var = tk.BooleanVar(value=bool(rango.get("enabled", True)))
        ttk.Checkbutton(fila, text="Activar", variable=activa_var).pack(side="left", padx=(0, 5))
        ttk.Label(fila, text="Monedas desde").pack(side="left")
        minimo = tk.Entry(fila, width=5, justify="center")
        minimo.insert(0, str(int(rango.get("min_coins", 1))))
        minimo.pack(side="left", padx=(3, 5))
        ttk.Label(fila, text="hasta").pack(side="left")
        maximo = tk.Entry(fila, width=5, justify="center")
        maximo.insert(0, str(int(rango.get("max_coins", 1))))
        maximo.pack(side="left", padx=(3, 8))
        ttk.Label(fila, text="suma [HH]:[MM]:[SS]").pack(side="left")
        total = max(1, int(float(rango.get("seconds", 1))))
        hh, rem = divmod(total, 3600)
        mm, ss = divmod(rem, 60)
        campos = []
        for valor in (hh, mm, ss):
            campo = tk.Entry(fila, width=3, justify="center")
            campo.insert(0, f"{valor:02d}")
            campo.pack(side="left", padx=1)
            campos.append(campo)
            if len(campos) < 3:
                ttk.Label(fila, text=":").pack(side="left")
        boton = tk.Button(fila, text="×", width=2, command=lambda f=fila: self.eliminar_fila_rango_regalo(f))
        boton.pack(side="left", padx=(6, 0))
        self.gift_range_widgets.append({"frame": fila, "min": minimo, "max": maximo, "time": campos, "enabled": activa_var})

    def eliminar_fila_rango_regalo(self, frame):
        self.gift_range_widgets = [r for r in self.gift_range_widgets if r["frame"] is not frame]
        frame.destroy()

    def agregar_rango_regalo(self):
        self.crear_fila_rango_regalo({"min_coins": 1, "max_coins": 10, "seconds": 1})

    def obtener_config_timer(self):
        valores = {"start_minutes": 10, "coin_seconds": 1, "follow_seconds": 60, "like_seconds": 0.001, "gift_coin_ranges": []}
        try:
            valores["start_minutes"] = self.obtener_tiempo_inicial_timer() / 60.0
        except Exception:
            valores["start_minutes"] = float(TIMER_SETTINGS.get("start_minutes", 10))
        # Valores de los controles −/+ con límites estrictos.
        valores["coin_seconds"] = max(1.0, min(10.0, float(TIMER_SETTINGS.get("coin_seconds", 1))))
        valores["follow_seconds"] = max(60.0, min(1800.0, float(TIMER_SETTINGS.get("follow_seconds", 60))))
        valores["like_seconds"] = max(0.001, min(0.030, float(TIMER_SETTINGS.get("like_seconds", 0.001))))
        for key in ("coin_enabled", "follow_enabled", "like_enabled"):
            valores[key] = bool(getattr(self, "timer_enabled_vars", {}).get(
                key.replace("_enabled", "_seconds"), tk.BooleanVar(value=TIMER_SETTINGS.get(key, True))
            ).get())
        for row in getattr(self, "gift_range_widgets", []):
            try:
                minimo = int(row["min"].get())
                maximo = int(row["max"].get())
                hh, mm, ss = [int(c.get() or 0) for c in row["time"]]
                if minimo < 1 or maximo < minimo or min(hh, mm, ss) < 0 or mm > 59 or ss > 59:
                    continue
                segundos = hh * 3600 + mm * 60 + ss
                if segundos > 0:
                    valores["gift_coin_ranges"].append({
                        "min_coins": minimo, "max_coins": maximo, "seconds": segundos,
                        "enabled": bool(row.get("enabled").get()) if row.get("enabled") else True
                    })
            except (ValueError, TypeError):
                continue
        TIMER_SETTINGS.update(valores)
        return valores

    def guardar_alertas_emotes_personalizadas(self):
        resultado=[]
        for r in getattr(self,'alertas_emotes_personalizadas',[]):
            try:
                seleccionado=r['combo'].get().strip()
                nombre=r['nombre'].get().strip()
                if not seleccionado and not r['emote_id'] and not r.get('url'): continue
                item=next((x for x in self.catalogo_emotes_personalizados if x.get('name')==seleccionado),{})
                resultado.append({
                    'emote':seleccionado,
                    'nombre':nombre,
                    'url':r['entry'].get().strip(),
                    'emote_id':str(item.get('id') or r.get('emote_id') or ''),
                    'emote_image_url':str(item.get('url') or r.get('url') or ''),
                    'activar':bool(r['activar_var'].get())
                })
            except Exception: pass
        return resultado

    def al_cerrar(self):
        try:
            limite_val = int(self.entry_limite.get())
        except ValueError:
            limite_val = 100
        try:
            nivel_sub_minimo = int(self.entry_nivel_sub.get())
        except ValueError:
            nivel_sub_minimo = 1

        datos_guardar = {
            'usuario': self.entry_user.get().strip(),
            'volumen': float(self.slider_volumen.get()),
            'volumen_alertas': float(self.slider_volumen_alertas.get()),
            'voz': self.combo_voz.get(),
            'motor_tts': self.combo_motor_tts.get(),
            'idioma_gtts': self.combo_idioma_gtts.get(),
            'velocidad': self.combo_vel.get(),
            'tono': self.combo_tono.get(),
            'limite_caracteres': limite_val,
            'palabras_censuradas': self.entry_censura.get(),
            'reemplazos': self.entry_reemplazos.get(),
            'restringir_subs': self.restringir_subs.get(),
            'nivel_sub_minimo': nivel_sub_minimo,
            'restringir_mods': self.restringir_mods.get(),
            'restringir_lista': self.restringir_lista.get(),
            'no_leer_usuario': self.no_leer_usuario.get(),
            'no_leer_respuestas': self.no_leer_respuestas.get(),
            'lista_blanca': self.entry_lista.get(),
            'alerta_regalos': self.alerta_regalos.get(),
            'agradecer_regalos': self.agradecer_regalos.get(),
            'alerta_follows': self.alerta_follows.get(),
            'alerta_likes_general': self.alerta_likes_general.get(),
            'meta_likes_general': self.obtener_meta_likes_general(),
            'repetir_likes_general': self.repetir_likes_general.get(),
            'alerta_likes_persona': self.alerta_likes_persona.get(),
            'meta_likes_persona': self.obtener_meta_likes_persona(),
            'repetir_likes_persona': self.repetir_likes_persona.get(),
            'url_regalo': self.entry_url_regalo.get(),
            'url_follow': self.entry_url_follow.get(),
            'url_like_general': self.entry_url_like_general.get(),
            'url_like_persona': self.entry_url_like_persona.get(),
            'alertas_regalos_personalizadas': [
                {'regalo': r['combo'].get().strip(), 'sonido': r['entry'].get().strip(), 'activar': bool(r['activar_var'].get())}
                for r in getattr(self,'alertas_regalos_personalizadas',[]) if r['combo'].get().strip()
            ],
            'alertas_emotes_personalizadas': self.guardar_alertas_emotes_personalizadas(),
            'fuente_interfaz': self.fuente_actual,
            'timer_settings': self.obtener_config_timer(),
            'timer_design': getattr(self, 'timer_design_combo', None).get() if getattr(self, 'timer_design_combo', None) else 'Clásico',
        }

        designs_to_save = {}
        for endpoint, cfg in getattr(self, 'widget_configs', {}).items():
            designs_to_save[endpoint] = {
                'title': cfg['title_entry'].get().strip(),
                'design': cfg.get('design_values', {}).get(
                    cfg['design_combo'].get().strip(), cfg['design_combo'].get().strip()
                ),
                'max': cfg['max_entry'].get().strip() if cfg.get('max_entry') is not None else '5',
                'target': cfg['target_entry'].get().strip() if cfg.get('target_entry') is not None else '100',
                'custom': dict(cfg.get('custom', {}) or {})
            }
        datos_guardar['widget_designs'] = designs_to_save

        guardar_configuracion(datos_guardar)
        self.root.destroy()

gui = PanelControl()
actualizar_audio_config_cache(gui)
def extraer_o_limpiar_emojis(texto, max_emojis):
    # Normaliza en NFC para conservar la ñ/Ñ y las vocales acentuadas.
    # NFKD + eliminación de marcas combinantes convertía "ñ" en "n".
    texto_normalizado = unicodedata.normalize('NFC', str(texto or ''))
    texto_base = texto_normalizado
    conteo = 0
    resultado = []
    for caracter in texto_base:
        codepoint = ord(caracter)
        es_emoji = 128512 <= codepoint <= 128591 or 127744 <= codepoint <= 128511 or (128640 <= codepoint <= 128767) or (129280 <= codepoint <= 129535) or (129648 <= codepoint <= 129791)
        if es_emoji:
            if conteo < max_emojis:
                resultado.append(caracter)
                conteo += 1
        else:
            resultado.append(caracter)
    texto_filtrado = ''.join(resultado)
    return re.sub('[^\\w\\s\\d@._\\-\\U00010000-\\U0010FFFF]', '', texto_filtrado).strip()
def normalizar_texto(texto):
    return extraer_o_limpiar_emojis(texto, max_emojis=0)
def aplicar_diccionario_reemplazos(texto, diccionario):
    for original, reemplazo in diccionario.items():
        patron = re.compile('\\b' + re.escape(original) + '\\b', re.IGNORECASE)
        texto = patron.sub(reemplazo, texto)
    return texto
async def generar_audio_bytes(texto, voz, velocidad, tono, motor='Edge TTS'):
    """Genera audio MP3 y verifica que el motor realmente haya devuelto sonido."""
    if str(motor).strip().lower() == 'gtts':
        if gTTS is None:
            raise RuntimeError('Falta instalar gTTS. Ejecuta: pip install gTTS')
        idioma = str(config.get('idioma_gtts', 'es') or 'es').strip().lower()
        buffer = io.BytesIO()
        # gTTS es síncrono; se ejecuta en el hilo de audio, no en la interfaz.
        gTTS(text=texto, lang=idioma, slow=False).write_to_fp(buffer)
        if buffer.tell() <= 0:
            buffer.close()
            raise RuntimeError('gTTS terminó sin devolver audio.')
        buffer.seek(0)
        return buffer

    communicate = edge_tts.Communicate(texto, voz, rate=velocidad, pitch=tono)
    data = bytearray()
    async for chunk in communicate.stream():
        if chunk.get('type') == 'audio':
            data.extend(chunk.get('data') or b'')
    if not data:
        raise RuntimeError('Edge TTS no devolvió audio (respuesta vacía).')
    return io.BytesIO(data)

def generar_audio_con_reintento(loop, texto, voz, velocidad, tono, motor):
    """Recupera fallos transitorios de Edge TTS sin cambiar la voz elegida."""
    es_edge = str(motor).strip().lower() != 'gtts'
    # Los errores de respuesta vacía pueden ser transitorios.
    intentos = 3 if es_edge else 1
    ultimo_error = None
    for intento in range(intentos):
        try:
            return loop.run_until_complete(
                generar_audio_bytes(texto, voz, velocidad, tono, motor)
            )
        except Exception as exc:
            ultimo_error = exc
            if intento + 1 >= intentos:
                break
            espera = intento + 1
            gui.agregar_log(
                f'[TTS] Falló la voz "{voz}" (intento {intento + 1}/{intentos}); '
                f'reintentando en {espera} s con la misma voz.'
            )
            time.sleep(espera)
    raise RuntimeError(
        f'Motor={motor}; voz={voz}; no se pudo generar audio tras '
        f'{intentos} intento(s): {ultimo_error}'
    ) from ultimo_error

def procesar_audio():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    while True:
        texto = cola_mensajes.get()
        audio_buffer = None
        try:
            if not gui.audio_pausado:
                with AUDIO_CONFIG_LOCK:
                    audio_cfg = dict(AUDIO_CONFIG)
                voz_actual = audio_cfg.get('voz', VOZ_TTS)
                vel_actual = audio_cfg.get('velocidad', VELOCIDAD_AUDIO)
                tono_actual = audio_cfg.get('tono', TONO_TTS)
                motor_actual = audio_cfg.get('motor', 'Edge TTS')
                audio_buffer = generar_audio_con_reintento(
                    loop, texto, voz_actual, vel_actual, tono_actual, motor_actual
                )
                audio_buffer.seek(0)
                sonido = pygame.mixer.Sound(audio_buffer)
                canal_tts = pygame.mixer.find_channel(True)
                if canal_tts:
                    volumen_tts_real = float(audio_cfg.get('volumen_tts', 0.8)) * 0.6
                    canal_tts.set_volume(volumen_tts_real)
                    canal_tts.play(sonido)
                    # La reproducción se vigila desde este hilo de audio y no depende
                    # de que Tk esté visible, enfocada o restaurada.
                    while canal_tts.get_busy():
                        time.sleep(0.05)
                else:
                    gui.agregar_log('[TTS] No hay canal de audio disponible para reproducir.')
        except Exception as e:
            gui.agregar_log(f'[Error Audio TTS] {e}')
        finally:
            if audio_buffer is not None:
                try:
                    audio_buffer.close()
                except Exception:
                    pass
            cola_mensajes.task_done()
            try:
                gui.root.after(
                    0,
                    lambda: gui.lbl_cola.config(text=f'En cola: {cola_mensajes.qsize()}/50')
                )
            except Exception:
                pass

threading.Thread(target=procesar_audio, daemon=True).start()
def enviar_a_voz(mensaje, forzar=False):
    if not gui.conectado and (not forzar):
            return
    try:
        cola_mensajes.put(mensaje, timeout=0.2)
        gui.agregar_log(f'➥ {mensaje}')
    except queue.Full:
        gui.agregar_log('⚠ Cola llena')
def es_suscriptor_nivel_minimo(user, nivel_minimo: int) -> bool:
    is_sub = getattr(user, 'is_subscriber', False)
    badges = getattr(user, 'badges', []) or getattr(user, 'badge_list', []) or []
    for badge in badges:
        badge_str = str(badge).lower()
        if any((term in badge_str for term in ['subscriber', 'sub', 'sub_grade', 'fans', 'member'])):
            is_sub = True
            level = 0
            if isinstance(badge, dict):
                level = badge.get('level') or badge.get('sub_level') or 0
            else:
                priv_log = getattr(badge, 'privilege_log_extra', None)
                if priv_log:
                    level = getattr(priv_log, 'level', 0)
                else:
                    level = getattr(badge, 'level', getattr(badge, 'sub_level', 0))
            try:
                level = int(level)
            except (ValueError, TypeError):
                level = 0
            if level >= nivel_minimo:
                return True
    if is_sub and nivel_minimo <= 1:
            return True
    return False
def es_moderador(user) -> bool:
    if getattr(user, 'is_moderator', False) or getattr(user, 'is_admin', False):
        return True
    else:
        user_str = str(user).lower()
        if 'moderator' in user_str or 'admin' in user_str:
            return True
        else:
            badges = getattr(user, 'badges', []) or getattr(user, 'badge_list', []) or []
            for badge in badges:
                badge_str = str(badge).lower()
                if 'moderator' in badge_str or 'admin' in badge_str:
                    return True
            return False
def es_respuesta_a_otro_usuario(event, comentario=""):
    """Detecta respuestas y comentarios dirigidos a otro usuario mediante @mencion.

    Además de los campos de respuesta de TikTokLive, se revisa el texto del comentario.
    Esto permite bloquear casos como: "@patobot hola" o "@usuario hola", aunque
    la versión de TikTokLive no exponga el dato de respuesta en el evento.
    """
    # Si el texto contiene una @mención, se considera un comentario dirigido a otro usuario.
    # Ejemplos: "@patobot hola", "hola @patobot".
    try:
        if comentario and re.search(r"(?:^|\s)@[\w.\-]+", str(comentario), re.UNICODE):
            return True
    except Exception:
        pass

    # Indicadores booleanos explícitos.
    for attr in ("is_reply", "is_reply_comment", "is_reply_to_comment"):
        try:
            value = getattr(event, attr, None)
            if value is True:
                return True
        except Exception:
            pass

    # Referencias directas al comentario/usuario padre.
    reply_attrs = (
        "reply_to", "reply_to_user", "reply_to_comment", "reply_to_message",
        "parent_comment", "parent_message", "parent", "reply", "reply_info",
        "reply_data", "reply_to_id", "reply_id", "parent_id"
    )
    for attr in reply_attrs:
        try:
            value = getattr(event, attr, None)
            if value not in (None, "", 0, False, [], {}, ()):
                return True
        except Exception:
            pass

    # Algunas versiones guardan la información dentro de diccionarios/objetos internos.
    try:
        data = getattr(event, "__dict__", {}) or {}
        for key, value in data.items():
            key_norm = str(key).lower()
            if any(term in key_norm for term in ("reply", "parent")):
                if value not in (None, "", 0, False, [], {}, ()):
                    return True
    except Exception:
        pass

    return False

def iniciar_tiktok(unique_id, connection_id):
    retry_delay = 2.0
    while True:
        if getattr(gui, 'tiktok_stop_requested', False) or connection_id != getattr(gui, 'tiktok_connection_id', connection_id):
            return
        try:
            clean_id = re.sub(r"\s+", "", str(unique_id or "")).lstrip("@").strip()
            if not clean_id:
                raise ValueError('Usuario de TikTok vacío')
            if getattr(gui, 'tiktok_stop_requested', False) or connection_id != getattr(gui, 'tiktok_connection_id', connection_id):
                return
            gui.actualizar_estado(f'Conectando a @{clean_id}...', '#f9e2af')
            gui.client_tiktok = TikTokLiveClient(unique_id=clean_id)
            @gui.client_tiktok.on(ConnectEvent)
            async def on_connect(event: ConnectEvent):
                global CONTADOR_LIKES_GENERAL
                global TIEMPO_INICIO
                if getattr(gui, 'tiktok_stop_requested', False) or connection_id != getattr(gui, 'tiktok_connection_id', connection_id):
                    return
                gui.conectado = True
                gui.tiempo_conexion_inicio = time.time()
                TIEMPO_INICIO = time.time()
                CONTADOR_LIKES_GENERAL = 0
                LIKES_POR_USUARIO.clear()
                DONACIONES_POR_USUARIO.clear()
                LIKES_META_POR_USUARIO.clear()
                AVATARES_POR_USUARIO.clear()
                NOMBRES_POR_USUARIO.clear()
                HISTORIAL_RECIENTE.clear()
                gui.actualizar_estado(f'Conectado a @{clean_id}', '#a6e3a1')
                gui.agregar_log(f'( •)< Conectado exitosamente al Live @{clean_id}')
                gui.root.after(500, gui.actualizar_catalogo_desde_tiktok)
                gui.root.after(2000, gui.actualizar_catalogo_desde_tiktok)
                gui.root.after(2500, gui.programar_actualizacion_regalos)
            @gui.client_tiktok.on(RoomUserSeqEvent)
            async def on_room_user_seq(event: RoomUserSeqEvent):
                if not gui.conectado:
                    return
                # TikTokLive puede cambiar el nombre del campo según la versión.
                viewers = (
                    getattr(event, 'viewer_count', None)
                    or getattr(event, 'total', None)
                    or getattr(event, 'total_user_count', None)
                    or getattr(event, 'user_count', None)
                    or getattr(event, 'online_user_count', None)
                    or getattr(event, 'member_count', None)
                )
                if viewers is None:
                    data = getattr(event, '__dict__', {}) or {}
                    for key in ('viewer_count', 'total', 'total_user_count', 'user_count', 'online_user_count', 'member_count'):
                        if data.get(key) is not None:
                            viewers = data.get(key)
                            break
                try:
                    STATS['viewers'] = max(0, int(viewers))
                    gui.actualizar_metricas_ui()
                except (ValueError, TypeError):
                    pass

            @gui.client_tiktok.on(CommentEvent)
            async def on_comment(event: CommentEvent):
                # Los emotes tambien pueden llegar dentro de CommentEvent.emotes.
                # Los procesamos aqui para que aparezcan en el ComboBox en cuanto
                # alguien envie un emote, incluso si TikTok no emite EmoteChatEvent.
                if gui.conectado and getattr(event, 'emotes', None):
                    try:
                        await procesar_emote_personalizado(event)
                    except Exception as e:
                        gui.agregar_log(f'[Error Emote en comentario]: {e}')
                # ***<module>.iniciar_tiktok.on_comment: Failure: Different control flow
                if not gui.conectado:
                    return
                else:
                    user = event.user
                    username = str(getattr(user, 'unique_id', getattr(user, 'unique_id_str', ''))).lower()
                    nickname = str(getattr(user, 'nickname', username))
                    nombre_visible = obtener_nombre_usuario(user)
                    comentario = event.comment.strip()
                    if gui.no_leer_respuestas.get() and es_respuesta_a_otro_usuario(event, comentario):
                        gui.agregar_log(f'[FILTRO] Respuesta de  {normalizar_texto(username)} omitida.')
                        return
                    if time.time() - TIEMPO_INICIO < 2:
                        return
                    else:
                        if comentario.startswith('!'):
                            if (comentario, nickname or username, user):
                                return
                        censuradas = gui.obtener_palabras_censuradas()
                        for palabra in censuradas:
                            if palabra in comentario.lower():
                                gui.agregar_log(f'[CENSURADO] Comentario de @{normalizar_texto(username)} omitido.')
                                return
                        modo_sub = bool(gui.restringir_subs.get())
                        modo_mod = bool(gui.restringir_mods.get())
                        modo_lista = bool(gui.restringir_lista.get())
                        hay_restricciones = modo_sub or modo_mod or modo_lista
                        nivel_minimo = gui.obtener_nivel_minimo_sub()
                        es_sub = es_suscriptor_nivel_minimo(user, nivel_minimo)
                        es_mod = es_moderador(user)
                        esta_en_lista = username in gui.obtener_usuarios_lista_blanca()
                        permitido = not hay_restricciones or (modo_sub and es_sub) or (modo_mod and es_mod) or (modo_lista and esta_en_lista)
                        if permitido:
                            # ANTISPAM: elimina repeticiones consecutivas de la misma palabra.
                            # Ejemplo: "hola hola hola hola" -> "hola".
                            palabras = comentario.split()
                            reducidas = []
                            ultima_palabra = None
                            for palabra in palabras:
                                clave = palabra.casefold().strip('.,!?¿¡:;')
                                if clave != ultima_palabra:
                                    reducidas.append(palabra)
                                    ultima_palabra = clave
                            comentario = ' '.join(reducidas)

                            id_mensaje = f'{username}:{comentario}'
                            if id_mensaje in HISTORIAL_RECIENTE:
                                return
                            else:
                                HISTORIAL_RECIENTE.append(id_mensaje)
                                nombre_limpio = extraer_o_limpiar_emojis(nickname, max_emojis=0) or 'Usuario'
                                try:
                                    max_chars = int(gui.entry_limite.get())
                                except ValueError:
                                    max_chars = 100
                                comentario_recortado = comentario[:max_chars]
                                dicc_reemplazos = gui.obtener_diccionario_reemplazos()
                                comentario_procesado = aplicar_diccionario_reemplazos(comentario_recortado, dicc_reemplazos)
                                comentario_normalizado = extraer_o_limpiar_emojis(comentario_procesado, max_emojis=1)
                                STATS['comentarios'] += 1
                                gui.actualizar_metricas_ui()
                                if gui.no_leer_usuario.get():
                                    enviar_a_voz(comentario_normalizado)
                                else:
                                    enviar_a_voz(f'{nombre_limpio} dice: {comentario_normalizado}')
            async def procesar_emote_personalizado(event):
                if not gui.conectado: return
                user=getattr(event,'user',None)
                username=str(getattr(user,'unique_id',getattr(user,'unique_id_str','')) or '').lower().strip()
                nickname=str(getattr(user,'nickname',username) or username)
                nombre_limpio=extraer_o_limpiar_emojis(nickname,max_emojis=0) or 'Usuario'
                emotes=getattr(event,'emote_list',None) or getattr(event,'emotes',None) or getattr(event,'emote',None) or []
                if not isinstance(emotes,(list,tuple,set)): emotes=[emotes]
                vistos=set()
                for item in emotes:
                    try:
                        # En CommentEvent, TikTokLive entrega EmoteWithIndex;
                        # el emote real está dentro de item.emote.
                        emote=getattr(item,'emote',None) or item
                        url,emote_id=gui.obtener_datos_emote(emote); clave=url or emote_id
                        if not clave or clave in vistos: continue
                        vistos.add(clave); gui.registrar_emote_catalogo(emote)
                        sonido=gui.obtener_alerta_emote(emote)
                        if not sonido: continue
                        key=(username,clave); ahora=time.monotonic()
                        if ahora-ULTIMAS_ALERTAS_EMOTE.get(key,0.0)<5.0: continue
                        ULTIMAS_ALERTAS_EMOTE[key]=ahora
                        reproducir_sonido_url(sonido)
                        gui.agregar_log(f'Emote personalizado de {nombre_limpio} activado (ID: {emote_id or "sin ID"})')
                    except Exception as e: gui.agregar_log(f'[Error Emote]: {e}')

            if EmoteChatEvent is not None:
                @gui.client_tiktok.on(EmoteChatEvent)
                async def on_emote_chat(event: EmoteChatEvent):
                    await procesar_emote_personalizado(event)

            def permitir_alerta_regalo_antispam(username, regalo):
                """Permite una alerta por regalo/usuario dentro de una ventana corta.

                Los regalos siguen contabilizándose y apareciendo en el log;
                únicamente se evita reproducir repetidamente el sonido de alerta.
                """
                ahora = time.monotonic()
                clave = (
                    str(username or '').casefold().strip(),
                    nombre_regalo_normalizado(regalo)
                )

                ultimo = ULTIMAS_ALERTAS_REGALO.get(clave, 0.0)
                if ahora - ultimo < ANTISPAM_REGALOS_SEGUNDOS:
                    return False

                ULTIMAS_ALERTAS_REGALO[clave] = ahora

                # Limpieza ligera para que el diccionario no crezca durante Lives largos.
                if len(ULTIMAS_ALERTAS_REGALO) > 500:
                    limite = ahora - (ANTISPAM_REGALOS_SEGUNDOS * 4)
                    for k, t in list(ULTIMAS_ALERTAS_REGALO.items()):
                        if t < limite:
                            ULTIMAS_ALERTAS_REGALO.pop(k, None)

                return True

            @gui.client_tiktok.on(GiftEvent)
            async def on_gift(event: GiftEvent):
                global ULTIMO_REGALO, ULTIMA_ACCION
                if not gui.conectado:
                    return
                else:
                    es_combo_activo = getattr(event, 'repeat_count', 1) > 1 and (not getattr(event, 'repeat_end', True))
                    if es_combo_activo:
                        return
                    else:
                        nickname = getattr(event.user, 'nickname', 'Alguien')
                        nombre_limpio = obtener_nombre_usuario(event.user)
                        if nombre_limpio == 'Usuario':
                            nombre_limpio = extraer_o_limpiar_emojis(nickname, max_emojis=1) or 'Usuario'
                        avatar_url = obtener_avatar_usuario(event.user)
                        username = str(getattr(event.user, 'unique_id', getattr(event.user, 'unique_id_str', '')) or '').lower()
                        if avatar_url and username:
                            AVATARES_POR_USUARIO[username] = avatar_url
                        regalo = getattr(event.gift, 'name', 'un regalo')
                        try:
                            if regalo and not any(nombre_regalo_normalizado(x.get('name')) == nombre_regalo_normalizado(regalo) for x in getattr(gui,'catalogo_regalos',[])):
                                gui.catalogo_regalos.append({'id':str(getattr(event.gift,'id',regalo)),'name':regalo})
                                gui.root.after(0,lambda: gui.actualizar_catalogo_regalos(gui.catalogo_regalos))
                        except Exception: pass
                        cantidad = getattr(event, 'repeat_count', 1) or getattr(event.gift, 'count', 1)
                        try:
                            cantidad = max(1, int(cantidad))
                        except (TypeError, ValueError):
                            cantidad = 1

                        # Valor del regalo para el ranking de donadores.
                        # Se prueban los nombres usados por distintas versiones de TikTokLive.
                        valor_unitario = 0
                        for obj in (event.gift, event):
                            for attr in ('diamond_count', 'diamondCount', 'coins', 'coin_count', 'coinCount'):
                                try:
                                    valor = getattr(obj, attr, None)
                                    if valor is not None:
                                        valor_unitario = int(float(valor))
                                        if valor_unitario > 0:
                                            break
                                except (TypeError, ValueError):
                                    pass
                            if valor_unitario > 0:
                                break

                        monedas = max(0, valor_unitario * cantidad)
                        # El regalo suma el tiempo fijo del primer rango de monedas coincidente.
                        if monedas > 0:
                            for regla in TIMER_SETTINGS.get('gift_coin_ranges', []):
                                try:
                                    if not regla.get('enabled', True):
                                        continue
                                    minimo = int(regla.get('min_coins', 0))
                                    maximo = int(regla.get('max_coins', -1))
                                    if minimo <= monedas <= maximo:
                                        timer_add(float(regla.get('seconds', 0)))
                                        break
                                except (TypeError, ValueError, AttributeError):
                                    continue
                        elif not any(
                            int(r.get('min_coins', 0)) <= monedas <= int(r.get('max_coins', -1))
                            for r in TIMER_SETTINGS.get('gift_coin_ranges', [])
                            if r.get('enabled', True)
                        ):
                            # Compatibilidad: si TikTokLive no informa monedas, no se aplica
                            # incremento automático si no existe una regla coincidente activa.
                            pass
                        if username and monedas > 0:
                            DONACIONES_POR_USUARIO[username] += monedas

                        STATS['regalos'] += cantidad
                        ULTIMO_REGALO = {'user': nombre_limpio, 'gift': regalo, 'count': cantidad, 'coins': monedas}
                        ULTIMA_ACCION = {
                            'id': f'gift-{time.time_ns()}',
                            'type': 'gift',
                            'name': nombre_limpio,
                            'avatar': avatar_url or AVATARES_POR_USUARIO.get(username, ''),
                            'message': f'🎁 {nombre_limpio} envió x{cantidad} {regalo}',
                            'icon': '🎁',
                            'expires_at': time.time() + 5
                        }
                        gui.actualizar_metricas_ui()
                        broadcast_overlay_data()
                        gui.agregar_log(f'Ⰶ {nombre_limpio} envió x{cantidad} {regalo}')
                        # ANTISPAM DE ALERTAS DE REGALOS
                        # El regalo y sus estadísticas NO se bloquean. Solo se
                        # bloquea la reproducción repetida de la alerta sonora.
                        permitir_sonido = permitir_alerta_regalo_antispam(username, regalo)

                        if permitir_sonido:
                            if gui.alerta_regalos.get():
                                url = gui.entry_url_regalo.get().strip()
                                if url:
                                    reproducir_sonido_url(url)

                            sonido_regalo = gui.obtener_sonido_alerta_regalo(regalo)
                            if sonido_regalo:
                                reproducir_sonido_url(sonido_regalo)

                            # Agradecimiento por voz independiente de las alertas de sonido.
                            # ON: agradece; OFF: no dice el agradecimiento.
                            if gui.agradecer_regalos.get():
                                if cantidad > 1:
                                    enviar_a_voz(f'¡Gracias {nombre_limpio} por enviar {cantidad} {regalo}s!')
                                else:
                                    enviar_a_voz(f'¡Gracias {nombre_limpio} por enviar {regalo}!')
                                    
            @gui.client_tiktok.on(FollowEvent)
            async def on_follow(event: FollowEvent):
                global ULTIMO_SEGUIDOR, ULTIMA_ACCION
                if not gui.conectado:
                    return
                else:
                    nickname = getattr(event.user, 'nickname', 'Alguien')
                    username = str(getattr(event.user, 'unique_id', getattr(event.user, 'unique_id_str', '')) or '').lower()
                    avatar_url = obtener_avatar_usuario(event.user)
                    if avatar_url and username:
                        AVATARES_POR_USUARIO[username] = avatar_url
                    nombre_limpio = extraer_o_limpiar_emojis(nickname, max_emojis=1) or 'Usuario'
                    STATS['follows'] += 1
                    if TIMER_SETTINGS.get('follow_enabled', True):
                        timer_add(float(TIMER_SETTINGS.get('follow_seconds', 60)))
                    ULTIMO_SEGUIDOR = nombre_limpio
                    ULTIMA_ACCION = {
                        'id': f'follow-{time.time_ns()}',
                        'type': 'follow',
                        'name': nombre_limpio,
                        'avatar': avatar_url or AVATARES_POR_USUARIO.get(username, ''),
                        'message': f'💙 ¡Gracias {nombre_limpio} por seguir!',
                        'icon': '💙',
                        'expires_at': time.time() + 5
                    }
                    gui.actualizar_metricas_ui()
                    broadcast_overlay_data()
                    gui.agregar_log(f'{nombre_limpio} te ha seguido')
                    if gui.alerta_follows.get():
                        url = gui.entry_url_follow.get().strip()
                        if url:
                            reproducir_sonido_url(url)
            @gui.client_tiktok.on(LikeEvent)
            async def on_like(event: LikeEvent):
                global CONTADOR_LIKES_GENERAL, ULTIMA_ACCION, ULTIMO_LIKE_META
                if not gui.conectado:
                    return
                else:
                    user = event.user
                    username = str(getattr(user, 'unique_id', getattr(user, 'unique_id_str', 'anonimo'))).lower()
                    likes_recibidos = getattr(event, 'likes', None) or getattr(event, 'count', None) or getattr(event, 'label', 1)
                    try:
                        likes_recibidos = int(likes_recibidos)
                    except (ValueError, TypeError):
                        likes_recibidos = 1
                    STATS['likes_totales'] += likes_recibidos
                    if TIMER_SETTINGS.get('like_enabled', True):
                        timer_add(likes_recibidos * float(TIMER_SETTINGS.get('like_seconds', 0.001)))
                    nickname = getattr(user, 'nickname', username)
                    nombre_limpio = obtener_nombre_usuario(user)
                    if nombre_limpio == 'Usuario':
                        nombre_limpio = extraer_o_limpiar_emojis(nickname, max_emojis=1) or normalizar_texto(username) or 'Usuario'
                    avatar_url = obtener_avatar_usuario(user)
                    if avatar_url:
                        AVATARES_POR_USUARIO[username] = avatar_url
                    LIKES_POR_USUARIO[username] += likes_recibidos
                    gui.actualizar_metricas_ui()

                    # La acción de Likes se sincroniza con la meta individual:
                    # 50, 100, 150... según la meta configurada.
                    like_goal_reached = False
                    reached_milestone = 0

                    if gui.alerta_likes_persona.get():
                        meta_persona = max(1, gui.obtener_meta_likes_persona())
                        progreso_anterior = LIKES_META_POR_USUARIO[username]
                        progreso_nuevo = progreso_anterior + likes_recibidos

                        if gui.repetir_likes_persona.get():
                            metas_antes = progreso_anterior // meta_persona
                            metas_despues = progreso_nuevo // meta_persona
                            if metas_despues > metas_antes:
                                like_goal_reached = True
                                reached_milestone = metas_despues * meta_persona
                            LIKES_META_POR_USUARIO[username] = progreso_nuevo % meta_persona
                        elif progreso_nuevo >= meta_persona:
                            like_goal_reached = True
                            reached_milestone = meta_persona
                            LIKES_META_POR_USUARIO[username] = meta_persona
                        else:
                            LIKES_META_POR_USUARIO[username] = progreso_nuevo

                    # Mis Acciones solo muestra Likes cuando se alcanza la meta.
                    if like_goal_reached:
                        ULTIMA_ACCION = {
                            'id': f'like-goal-{time.time_ns()}',
                            'type': 'like',
                            'name': nombre_limpio,
                            'avatar': avatar_url,
                            'message': f'❤️ ¡{nombre_limpio} alcanzó {reached_milestone:,} likes!',
                            'icon': '❤️',
                            'likes_count': likes_recibidos,
                            'total_likes': LIKES_POR_USUARIO[username],
                            'goal_milestone': reached_milestone,
                            'expires_at': time.time() + 5
                        }

                    if gui.alerta_likes_general.get():
                        meta_general = gui.obtener_meta_likes_general()
                        CONTADOR_LIKES_GENERAL += likes_recibidos
                        if CONTADOR_LIKES_GENERAL >= meta_general:
                            gui.agregar_log(f'ᰔᩚ Meta alcanzada: {meta_general} likes!')
                            url_gen = gui.entry_url_like_general.get().strip()
                            if url_gen:
                                reproducir_sonido_url(url_gen)
                            if gui.repetir_likes_general.get():
                                CONTADOR_LIKES_GENERAL %= meta_general
                            else:
                                gui.alerta_likes_general.set(False)
                    if gui.alerta_likes_persona.get() and like_goal_reached:
                        gui.agregar_log(
                            f'♡ @{normalizar_texto(username)} alcanzó {reached_milestone} likes'
                        )
                        url_per = gui.entry_url_like_persona.get().strip()
                        if url_per:
                            reproducir_sonido_url(url_per)

                        if not gui.repetir_likes_persona.get():
                            gui.alerta_likes_persona.set(False)
                    meta_actual = max(1, gui.obtener_meta_likes_persona())
                    ULTIMO_LIKE_META = {
                        'name': nombre_limpio,
                        'progress': LIKES_META_POR_USUARIO[username],
                        'total': LIKES_POR_USUARIO[username],
                        'target': meta_actual,
                        'goal_reached': like_goal_reached,
                        'goal_milestone': reached_milestone
                    }
                    broadcast_overlay_data()
            gui.client_tiktok.run(fetch_gift_info=True)
            if getattr(gui, 'tiktok_stop_requested', False) or connection_id != getattr(gui, 'tiktok_connection_id', connection_id):
                return
            # Algunos cierres de websocket pueden terminar run() sin lanzar excepción.
            gui.conectado = False
            gui.tiempo_conexion_inicio = None
            gui.agregar_log('[TikTok] La conexión terminó; intentando reconectar...')
            gui.actualizar_estado('Reconectando...', '#f9e2af')
            gui.client_tiktok = None
            time.sleep(retry_delay)
            retry_delay = min(retry_delay * 2, 20.0)
        except Exception as e:
            if getattr(gui, 'tiktok_stop_requested', False) or connection_id != getattr(gui, 'tiktok_connection_id', connection_id):
                return
            gui.conectado = False
            gui.tiempo_conexion_inicio = None
            gui.client_tiktok = None
            gui.agregar_log(f'[TikTok] Conexión perdida: {e}')
            gui.actualizar_estado('Reconectando...', '#f9e2af')
            time.sleep(retry_delay)
            retry_delay = min(retry_delay * 2, 20.0)

gui.root.mainloop()