# VINIX7 · Demo pelaporan magang

Prototipe akademik untuk simulasi pelaporan MSIB Batch 4. Demonstrasi ini menggunakan data sintetis dan akun uji dengan hak akses sesuai peran. Gunakan hanya data sintetis saat mencoba aplikasi.

## Menjalankan aplikasi

1. Siapkan Python 3.12 dan instal dependensi dengan `python -m pip install -r requirements.txt`.
2. Siapkan proyek Supabase tersendiri dengan struktur basis data dan kebijakan akses yang sesuai. Tambahkan `SUPABASE_URL` dan `SUPABASE_KEY` melalui Streamlit Secrets. Gunakan hanya publishable key.
3. Jalankan `streamlit run app.py` atau pilih `app.py` sebagai berkas utama di Streamlit Community Cloud.

Repositori ini tidak menyertakan data, akun uji, kredensial, atau konfigurasi proyek Supabase. Berkas lisensi font tersedia di `assets/OFL.txt`.
