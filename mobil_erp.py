from datetime import datetime
import sqlite3
from typing import Any
import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Mini Stok & Sipariş",
    layout="centered",
)

DB_DOSYASI = "mini_erp.db"

# (alış_fiyati, satis_fiyati) — TL
VARSAYILAN_FIYATLAR: dict[str, tuple[float, float]] = {
    "kalem": (12.0, 25.0),
    "klasör": (45.0, 85.0),
    "klasor": (45.0, 85.0),
    "defter": (65.0, 120.0),
}
VARSAYILAN_DIGER_FIYAT: tuple[float, float] = (25.0, 50.0)


def fiyatlari_bul(urun_adi: str) -> tuple[float, float]:
    temiz = urun_adi.strip().lower()
    return VARSAYILAN_FIYATLAR.get(temiz, VARSAYILAN_DIGER_FIYAT)


def baglan() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_DOSYASI, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def veritabani_hazirla() -> None:
    conn = baglan()
    try:
        imlec = conn.cursor()
        imlec.execute(
            """
            CREATE TABLE IF NOT EXISTS Urunler (
                urun_id INTEGER PRIMARY KEY AUTOINCREMENT,
                urun_adi TEXT NOT NULL,
                stok_adedi INTEGER NOT NULL DEFAULT 0,
                kritik_sinir INTEGER NOT NULL DEFAULT 5,
                alis_fiyati REAL NOT NULL DEFAULT 25.0,
                satis_fiyati REAL NOT NULL DEFAULT 50.0
            )
            """
        )
        imlec.execute(
            """
            CREATE TABLE IF NOT EXISTS Hareketler (
                hareket_id INTEGER PRIMARY KEY AUTOINCREMENT,
                urun_id INTEGER NOT NULL,
                islem_tipi TEXT NOT NULL,
                adet INTEGER NOT NULL,
                firma TEXT NOT NULL DEFAULT '-',
                tutar REAL NOT NULL DEFAULT 0.0,
                tarih TEXT NOT NULL,
                FOREIGN KEY (urun_id) REFERENCES Urunler (urun_id)
            )
            """
        )

        imlec.execute("PRAGMA table_info(Urunler)")
        urun_sutunlari = {str(satir[1]) for satir in imlec.fetchall()}
        if "alis_fiyati" not in urun_sutunlari:
            imlec.execute(
                f"ALTER TABLE Urunler ADD COLUMN alis_fiyati REAL NOT NULL DEFAULT {VARSAYILAN_DIGER_FIYAT[0]}"
            )
        if "satis_fiyati" not in urun_sutunlari:
            if "birim_fiyat" in urun_sutunlari:
                imlec.execute(
                    f"ALTER TABLE Urunler ADD COLUMN satis_fiyati REAL NOT NULL DEFAULT {VARSAYILAN_DIGER_FIYAT[1]}"
                )
                imlec.execute("UPDATE Urunler SET satis_fiyati = birim_fiyat")
            else:
                imlec.execute(
                    f"ALTER TABLE Urunler ADD COLUMN satis_fiyati REAL NOT NULL DEFAULT {VARSAYILAN_DIGER_FIYAT[1]}"
                )

        imlec.execute("PRAGMA table_info(Hareketler)")
        hareket_sutunlari = {str(satir[1]) for satir in imlec.fetchall()}
        if "firma" not in hareket_sutunlari:
            imlec.execute("ALTER TABLE Hareketler ADD COLUMN firma TEXT NOT NULL DEFAULT '-'")
        if "tutar" not in hareket_sutunlari:
            imlec.execute("ALTER TABLE Hareketler ADD COLUMN tutar REAL NOT NULL DEFAULT 0.0")

        imlec.execute("SELECT urun_id, urun_adi, alis_fiyati, satis_fiyati FROM Urunler")
        mevcut_urunler = imlec.fetchall()
        for uid, uad, mevcut_alis, mevcut_satis in mevcut_urunler:
            temiz_ad = str(uad).strip().lower()
            if temiz_ad in VARSAYILAN_FIYATLAR:
                hedef_alis, hedef_satis = VARSAYILAN_FIYATLAR[temiz_ad]
                if float(mevcut_alis) != hedef_alis or float(mevcut_satis) != hedef_satis:
                    imlec.execute(
                        """
                        UPDATE Urunler
                        SET alis_fiyati = ?, satis_fiyati = ?
                        WHERE urun_id = ?
                        """,
                        (hedef_alis, hedef_satis, int(uid)),
                    )

        conn.commit()
    finally:
        conn.close()


def urunleri_getir() -> pd.DataFrame:
    conn = baglan()
    try:
        return pd.read_sql_query(
            """
            SELECT
                urun_id,
                urun_adi,
                stok_adedi,
                kritik_sinir,
                alis_fiyati,
                satis_fiyati
            FROM Urunler
            ORDER BY urun_id DESC
            """,
            conn,
        )
    finally:
        conn.close()


def finans_ve_hareketleri_getir() -> tuple[pd.DataFrame, pd.DataFrame, float, float, float]:
    conn = baglan()
    try:
        df_hareketler = pd.read_sql_query(
            """
            SELECT
                h.hareket_id AS "ID",
                u.urun_adi AS "Ürün",
                h.islem_tipi AS "İşlem Tipi",
                h.adet AS "Adet",
                h.firma AS "Firma",
                h.tutar AS "Tutar (TL)",
                h.tarih AS "Tarih"
            FROM Hareketler h
            JOIN Urunler u ON h.urun_id = u.urun_id
            ORDER BY h.hareket_id DESC
            LIMIT 100
            """,
            conn,
        )
        df_urun_gelir = pd.read_sql_query(
            """
            SELECT
                u.urun_adi AS "Ürün",
                COALESCE(SUM(CASE WHEN h.islem_tipi = 'Cikis' THEN h.tutar ELSE 0.0 END), 0.0) AS "Kazanılan",
                COALESCE(SUM(CASE WHEN h.islem_tipi = 'Giris' THEN h.tutar ELSE 0.0 END), 0.0) AS "Harcanan"
            FROM Urunler u
            LEFT JOIN Hareketler h ON h.urun_id = u.urun_id
            GROUP BY u.urun_id, u.urun_adi
            ORDER BY u.urun_id DESC
            """,
            conn,
        )
        ozet_df = pd.read_sql_query(
            """
            SELECT
                COALESCE(SUM(CASE WHEN islem_tipi = 'Giris' THEN tutar ELSE 0.0 END), 0.0) AS harcanan,
                COALESCE(SUM(CASE WHEN islem_tipi = 'Cikis' THEN tutar ELSE 0.0 END), 0.0) AS kazanilan
            FROM Hareketler
            """,
            conn,
        )
        harcanan = float(ozet_df["harcanan"].iloc[0]) if not ozet_df.empty else 0.0
        kazanilan = float(ozet_df["kazanilan"].iloc[0]) if not ozet_df.empty else 0.0
        net_kar = kazanilan - harcanan
        return df_hareketler, df_urun_gelir, harcanan, kazanilan, net_kar
    finally:
        conn.close()


def stok_grafigi_olustur(df_urunler: pd.DataFrame) -> alt.Chart:
    grafik_df = df_urunler[["urun_adi", "stok_adedi", "kritik_sinir"]].rename(
        columns={
            "urun_adi": "Ürün",
            "stok_adedi": "Stok",
            "kritik_sinir": "Kritik Sınır",
        }
    )
    return (
        alt.Chart(grafik_df)
        .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=44)
        .encode(
            x=alt.X(
                "Ürün:N",
                sort="-y",
                axis=alt.Axis(labelAngle=0, title=None, labelFontSize=12),
            ),
            y=alt.Y(
                "Stok:Q",
                scale=alt.Scale(domainMin=0),
                axis=alt.Axis(title="Adet", format="d"),
            ),
            color=alt.Color(
                "Ürün:N",
                legend=None,
                scale=alt.Scale(range=["#2DD4BF", "#38BDF8", "#818CF8", "#FBBF24"]),
            ),
            tooltip=[
                alt.Tooltip("Ürün:N"),
                alt.Tooltip("Stok:Q", title="Mevcut Stok"),
                alt.Tooltip("Kritik Sınır:Q", title="Kritik Sınır"),
            ],
        )
        .properties(height=270)
        .configure_view(strokeWidth=0)
    )


def finans_grafigi_olustur(df_urun_gelir: pd.DataFrame) -> alt.Chart:
    uzun_df = df_urun_gelir.melt(
        id_vars=["Ürün"],
        value_vars=["Kazanılan", "Harcanan"],
        var_name="Kalem",
        value_name="Tutar",
    )
    return (
        alt.Chart(uzun_df)
        .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
        .encode(
            x=alt.X(
                "Ürün:N",
                axis=alt.Axis(labelAngle=0, title=None, labelFontSize=12),
            ),
            xOffset=alt.XOffset("Kalem:N"),
            y=alt.Y(
                "Tutar:Q",
                scale=alt.Scale(domainMin=0),
                axis=alt.Axis(title="Tutar (TL)", format=",.0f"),
            ),
            color=alt.Color(
                "Kalem:N",
                title="Tür",
                scale=alt.Scale(
                    domain=["Kazanılan", "Harcanan"],
                    range=["#10B981", "#F87171"],
                ),
            ),
            tooltip=[
                alt.Tooltip("Ürün:N"),
                alt.Tooltip("Kalem:N", title="Tür"),
                alt.Tooltip("Tutar:Q", title="Tutar (TL)", format=",.2f"),
            ],
        )
        .properties(height=270)
        .configure_view(strokeWidth=0)
    )


def urun_ekle(
    urun_adi: str,
    baslangic_stok: int,
    kritik_sinir: int,
    alis_fiyati: float,
    satis_fiyati: float,
) -> None:
    conn = baglan()
    try:
        imlec = conn.cursor()
        imlec.execute(
            """
            INSERT INTO Urunler (urun_adi, stok_adedi, kritik_sinir, alis_fiyati, satis_fiyati)
            VALUES (?, ?, ?, ?, ?)
            """,
            (urun_adi, baslangic_stok, kritik_sinir, alis_fiyati, satis_fiyati),
        )
        conn.commit()
    finally:
        conn.close()


def hareket_kaydet(
    urun_id: int,
    islem_tipi: str,
    adet: int,
    yeni_stok: int,
    firma: str,
    tutar: float,
    tarih_str: str,
) -> None:
    conn = baglan()
    try:
        imlec = conn.cursor()
        imlec.execute(
            "UPDATE Urunler SET stok_adedi = ? WHERE urun_id = ?",
            (yeni_stok, urun_id),
        )
        imlec.execute(
            """
            INSERT INTO Hareketler (urun_id, islem_tipi, adet, firma, tutar, tarih)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (urun_id, islem_tipi, adet, firma, tutar, tarih_str),
        )
        conn.commit()
    finally:
        conn.close()


def hareket_sil_ve_geri_al(hareket_id: int) -> tuple[bool, str]:
    conn = baglan()
    try:
        imlec = conn.cursor()
        imlec.execute(
            """
            SELECT h.urun_id, h.islem_tipi, h.adet, u.urun_adi, u.stok_adedi
            FROM Hareketler h
            JOIN Urunler u ON h.urun_id = u.urun_id
            WHERE h.hareket_id = ?
            """,
            (hareket_id,),
        )
        kayit = imlec.fetchone()
        if not kayit:
            return False, "Seçilen hareket kaydı bulunamadı."

        urun_id, islem_tipi, adet, urun_adi, mevcut_stok = (
            int(kayit[0]),
            str(kayit[1]),
            int(kayit[2]),
            str(kayit[3]),
            int(kayit[4]),
        )

        if islem_tipi == "Giris":
            yeni_stok = mevcut_stok - adet
            if yeni_stok < 0:
                return (
                    False,
                    f"Bu giriş silinirse '{urun_adi}' stoğu negatife düşer ({yeni_stok}). Önce ilgili çıkışları düzenle.",
                )
        else:
            yeni_stok = mevcut_stok + adet

        imlec.execute(
            "UPDATE Urunler SET stok_adedi = ? WHERE urun_id = ?",
            (yeni_stok, urun_id),
        )
        imlec.execute("DELETE FROM Hareketler WHERE hareket_id = ?", (hareket_id,))
        conn.commit()
        return True, f"#{hareket_id} nolu hareket silindi. '{urun_adi}' stoğu {yeni_stok} olarak güncellendi."
    finally:
        conn.close()


veritabani_hazirla()

if "bildirim_basari" not in st.session_state:
    st.session_state["bildirim_basari"] = ""
if "bildirim_uyari" not in st.session_state:
    st.session_state["bildirim_uyari"] = ""

st.title("Mini Stok Defteri")
st.caption("Mobil uyumlu ilk ERP iskeleti")

if st.session_state["bildirim_basari"]:
    st.success(st.session_state["bildirim_basari"])
    st.session_state["bildirim_basari"] = ""

if st.session_state["bildirim_uyari"]:
    st.warning(st.session_state["bildirim_uyari"])
    st.session_state["bildirim_uyari"] = ""

ekran = st.radio(
    "Ekran Seçin",
    ["Stok Durumu", "Stok Giriş / Çıkış", "Yeni Ürün Ekle"],
    horizontal=True,
)

df_urunler = urunleri_getir()
df_hareketler, df_urun_gelir, harcanan, kazanilan, net_kar = finans_ve_hareketleri_getir()

if ekran == "Stok Durumu":
    if df_urunler.empty:
        st.info("Henüz kayıtlı ürün bulunmuyor.")
    else:
        kritik_maske = df_urunler["stok_adedi"] <= df_urunler["kritik_sinir"]
        kritik_urunler = df_urunler.loc[kritik_maske]

        if not kritik_urunler.empty:
            urun_listesi = ", ".join(str(x) for x in kritik_urunler["urun_adi"].tolist())
            st.warning(f"Kritik stok seviyesindeki ürünler: {urun_listesi}")

        col1, col2 = st.columns(2)
        col1.metric("Toplam Ürün Çeşidi", len(df_urunler))
        col2.metric("Kritik Seviyedeki Ürün", len(kritik_urunler))

        st.subheader("Mevcut Stok Listesi")
        st.dataframe(df_urunler, use_container_width=True, hide_index=True)

        st.subheader("Ürün Bazlı Stok Grafiği")
        st.altair_chart(stok_grafigi_olustur(df_urunler), use_container_width=True)

        st.subheader("Ürün Bazlı Gelir / Gider Grafiği")
        if not df_urun_gelir.empty:
            st.altair_chart(finans_grafigi_olustur(df_urun_gelir), use_container_width=True)

        stok_csv = df_urunler.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="Stok Raporunu İndir (CSV)",
            data=stok_csv,
            file_name="stok_raporu.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.subheader("Gelir / Gider Dengesi")
    f1, f2, f3 = st.columns(3)
    f1.metric("Harcanan", f"{harcanan:,.2f} TL")
    f2.metric("Kazanılan", f"{kazanilan:,.2f} TL")
    f3.metric("Net Kâr", f"{net_kar:,.2f} TL")

    st.subheader("Hareket Geçmişi ve Filtreleme")
    if df_hareketler.empty:
        st.info("Henüz stok hareketi bulunmuyor.")
    else:
        urun_filtre_secenekleri = ["Tümü"] + sorted(
            [str(x) for x in df_hareketler["Ürün"].unique().tolist()]
        )
        secili_urun_filtre = st.selectbox("Ürün Filtresi", urun_filtre_secenekleri)
        secili_tip_filtre = st.radio(
            "İşlem Tipi Filtresi",
            ["Tümü", "Giris", "Cikis"],
            horizontal=True,
        )
        firma_arama = st.text_input("Firma / Kaynak Ara", placeholder="Örn: ABC")

        filtreli_df = df_hareketler.copy()
        if secili_urun_filtre != "Tümü":
            filtreli_df = filtreli_df[filtreli_df["Ürün"] == secili_urun_filtre]
        if secili_tip_filtre != "Tümü":
            filtreli_df = filtreli_df[filtreli_df["İşlem Tipi"] == secili_tip_filtre]
        if firma_arama.strip():
            filtreli_df = filtreli_df[
                filtreli_df["Firma"].astype(str).str.contains(firma_arama.strip(), case=False, na=False)
            ]

        st.dataframe(filtreli_df, use_container_width=True, hide_index=True)

        hareket_csv = filtreli_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="Filtrelenmiş Hareket Raporunu İndir (CSV)",
            data=hareket_csv,
            file_name="hareket_raporu.csv",
            mime="text/csv",
            use_container_width=True,
        )

        with st.expander("Hatalı Hareketi Sil (Stoğu Geri Al)"):
            silinebilir_idler = [int(x) for x in filtreli_df["ID"].tolist()]
            if silinebilir_idler:
                secili_sil_id = st.selectbox("Silinecek Hareket ID", silinebilir_idler)
                if st.button("Seçili Hareketi Sil", use_container_width=True):
                    basarili, mesaj = hareket_sil_ve_geri_al(int(secili_sil_id))
                    if basarili:
                        st.session_state["bildirim_basari"] = mesaj
                        st.rerun()
                    else:
                        st.error(mesaj)
            else:
                st.caption("Filtreye uyan silinecek kayıt bulunmuyor.")

elif ekran == "Stok Giriş / Çıkış":
    if df_urunler.empty:
        st.info("Önce 'Yeni Ürün Ekle' sekmesinden ürün eklemelisin.")
    else:
        urun_adlari: list[str] = [str(x) for x in df_urunler["urun_adi"].tolist()]
        secilen_ad: str = st.selectbox("Ürün Seçin", urun_adlari)

        eslesen = df_urunler.loc[df_urunler["urun_adi"] == secilen_ad]
        secilen_satir: dict[str, Any] = eslesen.iloc[0].to_dict()
        urun_id = int(secilen_satir["urun_id"])
        mevcut_stok = int(secilen_satir["stok_adedi"])
        vars_alis, vars_satis = fiyatlari_bul(secilen_ad)
        alis_fiyati = float(secilen_satir.get("alis_fiyati", vars_alis))
        satis_fiyati = float(secilen_satir.get("satis_fiyati", vars_satis))

        st.caption(
            f"Mevcut stok: **{mevcut_stok}** adet | "
            f"Alış: **{alis_fiyati:,.2f} TL** | "
            f"Satış: **{satis_fiyati:,.2f} TL**"
        )

        islem_tipi: str = st.radio("İşlem Tipi", ["Giris", "Cikis"], horizontal=True)
        adet = int(st.number_input("Adet", min_value=1, step=1, value=1))

        if islem_tipi == "Cikis":
            hesaplanan_tutar = round(adet * satis_fiyati, 2)
            firma_girdisi: str = st.text_input("Gönderilen Firma", placeholder="Örn: ABC Lojistik")
            tutar = float(
                st.number_input(
                    "Kazanılan Tutar (TL) — Otomatik Hesaplanır",
                    min_value=0.0,
                    step=10.0,
                    value=hesaplanan_tutar,
                    format="%.2f",
                    key=f"tutar_cikis_{urun_id}_{adet}",
                )
            )
        else:
            hesaplanan_tutar = round(adet * alis_fiyati, 2)
            firma_girdisi = st.text_input("Tedarikçi / Kaynak", placeholder="Örn: Ana Tedarikçi")
            tutar = float(
                st.number_input(
                    "Harcanan Tutar (TL) — Otomatik Hesaplanır",
                    min_value=0.0,
                    step=10.0,
                    value=hesaplanan_tutar,
                    format="%.2f",
                    key=f"tutar_giris_{urun_id}_{adet}",
                )
            )

        if st.button("Hareketi Kaydet", use_container_width=True):
            temiz_firma = firma_girdisi.strip() if firma_girdisi.strip() else "-"
            if islem_tipi == "Cikis" and adet > mevcut_stok:
                st.error(f"Yetersiz stok! En fazla {mevcut_stok} adet çıkış yapabilirsin.")
            elif islem_tipi == "Cikis" and not firma_girdisi.strip():
                st.warning("Çıkış işlemi için lütfen firma adını gir.")
            else:
                yeni_stok = mevcut_stok + adet if islem_tipi == "Giris" else mevcut_stok - adet
                tarih_str = datetime.now().strftime("%Y-%m-%d %H:%M")

                hareket_kaydet(
                    urun_id=urun_id,
                    islem_tipi=islem_tipi,
                    adet=adet,
                    yeni_stok=yeni_stok,
                    firma=temiz_firma,
                    tutar=tutar,
                    tarih_str=tarih_str,
                )

                etiket = "Kazanç" if islem_tipi == "Cikis" else "Harcama"
                st.session_state["bildirim_basari"] = (
                    f"Kaydedildi! {secilen_ad} yeni stoğu: {yeni_stok} ({etiket}: {tutar:,.2f} TL)"
                )
                if yeni_stok == 0:
                    st.session_state["bildirim_uyari"] = f"{secilen_ad} ürününde stok kalmadı."
                st.rerun()

elif ekran == "Yeni Ürün Ekle":
    urun_adi_girdisi: str = st.text_input("Ürün Adı", placeholder="Örn: Not Defteri")
    baslangic_stok = int(st.number_input("Başlangıç Stok Adedi", min_value=0, step=1, value=0))
    kritik_sinir = int(st.number_input("Kritik Stok Sınırı", min_value=0, step=1, value=5))

    onerilen_alis, onerilen_satis = (
        fiyatlari_bul(urun_adi_girdisi) if urun_adi_girdisi.strip() else VARSAYILAN_DIGER_FIYAT
    )
    alis_fiyati_girdisi = float(
        st.number_input(
            "Birim Alış Fiyatı (TL)",
            min_value=0.0,
            step=5.0,
            value=onerilen_alis,
            format="%.2f",
        )
    )
    satis_fiyati_girdisi = float(
        st.number_input(
            "Birim Satış Fiyatı (TL)",
            min_value=0.0,
            step=5.0,
            value=onerilen_satis,
            format="%.2f",
        )
    )

    if st.button("Ürünü Kaydet", use_container_width=True):
        temiz_ad = urun_adi_girdisi.strip()
        if not temiz_ad:
            st.warning("Lütfen geçerli bir ürün adı gir.")
        else:
            urun_ekle(
                urun_adi=temiz_ad,
                baslangic_stok=baslangic_stok,
                kritik_sinir=kritik_sinir,
                alis_fiyati=alis_fiyati_girdisi,
                satis_fiyati=satis_fiyati_girdisi,
            )
            st.session_state["bildirim_basari"] = (
                f"'{temiz_ad}' ürünü (Alış: {alis_fiyati_girdisi:,.2f} TL, "
                f"Satış: {satis_fiyati_girdisi:,.2f} TL) stoğa eklendi!"
            )
            st.rerun()