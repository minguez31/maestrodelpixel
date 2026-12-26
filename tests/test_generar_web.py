import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generar_web as gw  # noqa: E402


SAMPLE_REVIEW = """Personal Racing es una propuesta arcade directa que sorprende desde el primer circuito.

La Experiencia:
El manejo responde con agilidad en cada curva y los trazados invitan a repetir vueltas.
La versión 2.0 añade charcos y físicas renovadas.

Lo mejor:
- Editor de pistas accesible y divertido
- Buena sensación de velocidad

Puntos a tener en cuenta:
* En saltos extremos cuesta controlar la recepción

Conclusión:
Un indie muy honesto para echar partidas rápidas.

Valoración:
Jugabilidad: ★★★★☆ (Muy divertida)
Apartado Técnico: ★★★★☆
Sonido: ★★★☆☆

¡Gracias por leer! Si te ha gustado, síguenos en Maestro del Pixel.
"""

SAMPLE_RECOMMENDED_HTML = """
<div class="review_box">
  <div class="header">A 3 personas les pareció útil esta reseña. A 1 persona le pareció divertida</div>
  <div class="review_award"></div>
  <div class="review_award"></div>
  <div class="title"><a href="https://steamcommunity.com/id/minguez31/recommended/5169750">Recomendado</a></div>
  <div class="hours">4,5 h registradas</div>
  <div class="content">Buen arcade indie<div class="postedDate">Publicada el 25 DIC</div></div>
  <span>El usuario recibió este producto de forma gratuita</span>
</div>
"""


class TestGenerarWeb(unittest.TestCase):
    def test_esc_prevents_xss(self):
        raw = '<script>alert("xss")</script>'
        escaped = gw.esc(raw)
        self.assertNotIn("<script>", escaped)
        self.assertIn("&lt;script&gt;", escaped)
        self.assertIn("&quot;xss&quot;", escaped)
        self.assertEqual(gw.esc("Byte &amp; Sprite"), "Byte &amp; Sprite")

    def test_clean_html_preserves_breaks(self):
        html_in = "Hola<br><b>Mundo</b> &amp; Cía"
        self.assertEqual(gw.clean_html(html_in), "Hola\nMundo & Cía")

    def test_parse_review_sections_structured_and_strips_signature(self):
        sec = gw.parse_review_sections(SAMPLE_REVIEW)
        self.assertIn("propuesta arcade directa", sec["intro"])
        self.assertIn("manejo responde", sec["experience"])
        self.assertEqual(len(sec["best"]), 2)
        self.assertEqual(sec["best"][0], "Editor de pistas accesible y divertido")
        self.assertEqual(sec["consider"], ["En saltos extremos cuesta controlar la recepción"])
        self.assertEqual(sec["conclusion"], "Un indie muy honesto para echar partidas rápidas.")
        self.assertEqual(len(sec["ratings"]), 3)
        self.assertEqual(sec["ratings"][0]["label"], "Jugabilidad")
        self.assertEqual(sec["ratings"][0]["stars"], 4)
        self.assertEqual(sec["ratings"][0]["note"], "Muy divertida")
        self.assertEqual(sec["avg_stars"], 3.7)
        self.assertNotIn("Gracias por leer", sec["conclusion"])

    def test_parse_review_sections_plain_text(self):
        sec = gw.parse_review_sections("Primer párrafo.\n\nSegundo párrafo de prueba.")
        self.assertEqual(sec["intro"], "Primer párrafo.")
        self.assertEqual(sec["raw_paragraphs"], ["Segundo párrafo de prueba."])
        self.assertIsNone(sec["avg_stars"])

    def test_parse_review_sections_legacy_table_ps_and_long_block(self):
        legacy = (
            "Primera frase interesante sobre un juego indie. Segunda frase del resumen. "
            "Tercera frase que ya cuenta las mecánicas en profundidad y con bastante detalle. "
            "Cuarta frase sobre los niveles, enemigos y ritmo de la partida.\n\n"
            "Valoración:\n"
            "Aspecto Puntuación\n"
            "Jugabilidad ★★★★☆\n"
            "Sonido ☆☆☆☆☆\n"
            "🗣️ Idioma: Textos en Español\n"
            "PS: Primero que nada, muchos gracias al desarrollador por proporcionarnos la clave.\n"
            "https://store.steampowered.com/curator/45041832-Maestro-del-Pixel-Pixel-Master/"
        )
        sec = gw.parse_review_sections(legacy)
        self.assertEqual(sec["language_note"], "Textos en Español")
        self.assertEqual([r["label"] for r in sec["ratings"]], ["Jugabilidad", "Sonido"])
        self.assertEqual([r["stars"] for r in sec["ratings"]], [4, 0])
        self.assertEqual(sec["avg_stars"], 2.0)
        self.assertNotIn("Aspecto", str(sec["ratings"]))
        self.assertNotIn("Primero que nada", sec["intro"] + " ".join(sec["raw_paragraphs"]))

    def test_parse_recommended_page_extracts_metrics(self):
        items = gw._parse_recommended_page(SAMPLE_RECOMMENDED_HTML)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["appid"], "5169750")
        self.assertEqual(it["helpful"], 3)
        self.assertEqual(it["funny"], 1)
        self.assertEqual(it["awards"], 2)
        self.assertEqual(it["hours"], 4.5)
        self.assertEqual(it["verdict"], "Recomendado")
        self.assertEqual(it["posted_label"], "25 DIC")
        self.assertTrue(it["received_free"])
        self.assertIn("Buen arcade indie", it["body_text"])

    def test_parse_es_date_to_iso(self):
        self.assertEqual(gw._parse_es_date_to_iso("15 de enero de 2025"), "2025-01-15")
        iso = gw._parse_es_date_to_iso("25 DIC")
        self.assertRegex(iso, r"^\d{4}-12-25$")

    def test_parse_hours_formats(self):
        self.assertEqual(gw._parse_hours("1,484.0"), 1484.0)
        self.assertEqual(gw._parse_hours("1.484,5"), 1484.5)
        self.assertEqual(gw._parse_hours("4,5"), 4.5)

    def test_render_article_page_valid_json_ld(self):
        sec = gw.parse_review_sections(SAMPLE_REVIEW)
        game = {
            "appid": "5169750",
            "title": 'Personal "Racing" <2.0>',
            "developers": ["Didac Studio"],
            "header_img": "https://example.com/header.jpg",
            "verdict": "Recomendado",
            "release_year": "2026",
            "curator_desc": "Corto",
            "has_full_review": True,
            "sections": sec,
            "helpful": 3,
            "received_free": True,
            "tags": ["Carreras", "Arcade"],
        }
        html_out = gw.render_article_page(game, None, None, genre_slugs={"Carreras": "carreras"})
        self.assertIn('<script type="application/ld+json">', html_out)
        ld_chunk = html_out.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
        ld_data = json.loads(ld_chunk)
        self.assertIsInstance(ld_data, list)
        self.assertEqual(ld_data[0]["@type"], "Review")
        self.assertEqual(ld_data[1]["@type"], "BreadcrumbList")
        self.assertEqual(ld_data[0]["itemReviewed"]["name"], 'Personal "Racing" <2.0>')
        self.assertEqual(ld_data[0]["reviewRating"]["ratingValue"], "3.7")
        self.assertNotIn('<2.0>', html_out.split("<h1>", 1)[1].split("</h1>", 1)[0])
        self.assertNotIn("h registradas", html_out)
        self.assertNotIn("datePublished", html_out)
        self.assertIn("Lanzamiento 2026", html_out)
        self.assertIn('../assets/favicon.ico', html_out)
        self.assertIn('../assets/logo-nav.png', html_out)
        self.assertIn('../genero/carreras.html', html_out)
        self.assertIn('../index.html?tag=Arcade#catalogo', html_out)

    def test_find_related_games_and_manifest(self):
        base = {"appid": "1", "has_full_review": True, "verdict": "Recomendado", "tags": ["Rol", "Indie"], "sections": {"avg_stars": 4.5}, "header_img": "h.jpg", "title": "A"}
        rel1 = {"appid": "2", "has_full_review": True, "verdict": "Recomendado", "tags": ["Rol", "Aventura"], "sections": {"avg_stars": 4.2}, "header_img": "h2.jpg", "title": "B", "developers": ["DevB"]}
        bad = {"appid": "3", "has_full_review": True, "verdict": "No recomendado", "tags": ["Rol"], "sections": {"avg_stars": 2.0}, "header_img": "h3.jpg", "title": "C"}
        found = gw.find_related_games(base, [base, rel1, bad], limit=3)
        self.assertEqual([g["appid"] for g in found], ["2"])
        mf = json.loads(gw.build_manifest())
        self.assertEqual(mf["short_name"], "Maestro del Pixel")
        p404 = gw.render_404_page()
        self.assertIn('data-page="404"', p404)
        self.assertIn("No hemos encontrado esa página", p404)
        self.assertIn("Content-Security-Policy", p404)

    def test_build_rss_and_sitemap_valid_xml(self):
        sec = gw.parse_review_sections(SAMPLE_REVIEW)
        games = [
            {
                "appid": "5169750",
                "title": "Personal Racing & Friends",
                "developers": ["Didac"],
                "header_img": "https://example.com/h.jpg",
                "verdict": "Recomendado",
                "iso_date": "2026-12-25",
                "curator_desc": "Muy entretenido",
                "sections": sec,
                "tags": ["Carreras"],
            }
        ]
        rss_xml = gw.build_rss(games)
        self.assertIn('<?xml-stylesheet type="text/xsl" href="rss.xsl"?>', rss_xml)
        rss_root = ET.fromstring(rss_xml)
        self.assertEqual(rss_root.tag, "rss")
        titles = [el.text for el in rss_root.findall("./channel/item/title")]
        self.assertEqual(titles, ["Personal Racing & Friends — Análisis en Maestro del Pixel"])

        xsl_root = ET.fromstring(gw.build_rss_xsl())
        self.assertTrue(xsl_root.tag.endswith("stylesheet"))

        sm_xml = gw.build_sitemap(games)
        sm_root = ET.fromstring(sm_xml)
        locs = [el.text for el in sm_root.iter() if el.tag.endswith("loc")]
        self.assertTrue(any(loc.endswith("/juego/5169750.html") for loc in locs))
        self.assertTrue(any(loc.endswith("/estudios.html") for loc in locs))

    def test_render_estudios_and_index_seo_and_form(self):
        stats = {"followers": 103, "total_curator": 409, "total_full": 302, "total_helpful": 233, "updated_str": "26/12/2026"}
        est_html = gw.render_estudios_page(stats)
        self.assertIn('id="devSubmissionForm"', est_html)
        self.assertIn("https://formsubmit.co", est_html)
        self.assertIn('id="copyEmailBtn"', est_html)
        self.assertIn("maestrodelpixel@gmail.com", est_html)
        self.assertIn('"@type": "ContactPage"', est_html)
        self.assertIn("Content-Security-Policy", est_html)
        self.assertIn('<script src="assets/site.js" defer></script>', est_html)

        sec = gw.parse_review_sections(SAMPLE_REVIEW)
        games = [
            {
                "appid": "5169750",
                "title": "Personal Racing",
                "developers": ["Dídac"],
                "header_img": "https://example.com/h.jpg",
                "verdict": "Recomendado",
                "release_year": "2026",
                "curator_desc": "Genial",
                "has_full_review": True,
                "sections": sec,
                "helpful": 2,
                "funny": 0,
                "awards": 0,
                "received_free": True,
                "tags": ["Carreras"],
            }
        ]
        cols = gw.build_genre_collections(games, min_count=1)
        self.assertEqual(cols[0]["slug"], "carreras")
        g_html = gw.render_genre_page(cols[0], cols)
        self.assertIn("Juegos indie de <span>Carreras</span> en español", g_html)
        self.assertIn('"@type": "CollectionPage"', g_html)
        self.assertIn("Content-Security-Policy", g_html)

        idx_html = gw.render_index_page(games, stats, cols)
        self.assertIn('"@type": "WebSite"', idx_html)
        self.assertIn('id="clearFiltersBtn"', idx_html)
        self.assertIn('data-mode="editorial"', idx_html)
        self.assertIn('href="genero/carreras.html"', idx_html)
        self.assertIn("Personal Racing", idx_html.split('id="grid"', 1)[1])
        self.assertNotIn("horas jugadas", idx_html.lower())
        self.assertNotIn("25 DIC", idx_html)
        self.assertIn("Content-Security-Policy", idx_html)
        self.assertIn('<script src="assets/site.js" defer></script>', idx_html)
        for page_html in (est_html, idx_html, g_html):
            self.assertNotIn("onclick=", page_html)
            self.assertNotIn("onerror=", page_html)
            self.assertNotRegex(page_html, r"<script(?![^>]*\bsrc=)(?![^>]*application/ld\+json)[^>]*>")

        site_js = (ROOT / "assets" / "site.js").read_text(encoding="utf-8")
        self.assertIn("https://formsubmit.co/ajax/maestrodelpixel@gmail.com", site_js)
        self.assertIn('assets/favicon.ico', idx_html)
        self.assertIn('assets/favicon-32x32.png', idx_html)
        self.assertIn('assets/apple-touch-icon.png', idx_html)
        self.assertIn('assets/logo-nav.png', idx_html)
        header_part = idx_html.split('<header class="site-header">', 1)[1].split("</header>", 1)[0]
        self.assertNotIn("rss.xml", header_part)

    def test_editorial_pick_filters_low_and_negative(self):
        self.assertTrue(gw._is_editorial_pick({"has_full_review": True, "verdict": "Recomendado", "sections": {"avg_stars": 4.1}}))
        self.assertFalse(gw._is_editorial_pick({"has_full_review": True, "verdict": "No recomendado", "sections": {"avg_stars": 4.5}}))
        self.assertFalse(gw._is_editorial_pick({"has_full_review": True, "verdict": "Recomendado", "sections": {"avg_stars": 3.2}}))
        self.assertFalse(gw._is_editorial_pick({"has_full_review": False, "verdict": "Recomendado", "sections": {"avg_stars": 4.5}}))
        self.assertFalse(gw._is_editorial_pick({"appid": "2919870", "has_full_review": True, "verdict": "Recomendado", "sections": {"avg_stars": 4.8}}))

    def test_imprescindibles_page_filters_and_csp(self):
        stats = {"followers": 105, "total_curator": 409, "total_full": 333, "total_helpful": 254, "updated_str": "26/12/2026"}
        g_top = {"appid": "10", "title": "Obra Maestra", "developers": ["DevA"], "header_img": "h.jpg", "verdict": "Recomendado", "release_year": "2026", "curator_desc": "Top", "has_full_review": True, "sections": {"avg_stars": 4.8, "intro": "Top"}, "helpful": 3, "funny": 0, "awards": 0, "tags": ["Rol"]}
        g_low = {"appid": "11", "title": "Normalito", "developers": ["DevB"], "header_img": "h2.jpg", "verdict": "Recomendado", "release_year": "2026", "curator_desc": "Ok", "has_full_review": True, "sections": {"avg_stars": 3.9, "intro": "Ok"}, "helpful": 0, "funny": 0, "awards": 0, "tags": ["Rol"]}
        g_bad = {"appid": "2919870", "title": "Lost Dreams", "developers": ["Cat"], "header_img": "h3.jpg", "verdict": "Recomendado", "release_year": "2025", "curator_desc": "Bad", "has_full_review": True, "sections": {"avg_stars": 4.8, "intro": "Capibara"}, "helpful": 7, "funny": 0, "awards": 0, "tags": ["Terror"]}
        imp_html = gw.render_imprescindibles_page([g_top, g_low, g_bad], stats)
        self.assertIn("Obra Maestra", imp_html)
        self.assertNotIn("Normalito", imp_html)
        self.assertNotIn("Lost Dreams", imp_html)
        self.assertIn("Content-Security-Policy", imp_html)


if __name__ == "__main__":
    unittest.main()
