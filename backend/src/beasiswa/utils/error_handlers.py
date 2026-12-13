"""Penanganan halaman galat 404 dan 500 di tingkat aplikasi."""
from __future__ import annotations

from flask import Flask, render_template, url_for


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found(_exc):
        return render_template(
            "error.html",
            code=404,
            title="Halaman tidak ditemukan",
            message="Tautan atau skema beasiswa yang kamu cari tidak tersedia.",
        ), 404

    @app.errorhandler(500)
    def server_error(_exc):
        tpl = app.jinja_env.get_template("error.html")
        return tpl.render(
            url_for=url_for,
            code=500,
            title="Terjadi gangguan",
            message="Maaf, sistem mengalami kendala saat memproses permintaan. Silakan coba lagi.",
        ), 500
