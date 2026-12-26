<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:output method="html" encoding="UTF-8" indent="yes"/>
  <xsl:template match="/">
    <html lang="es">
      <head>
        <meta charset="UTF-8"/>
        <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
        <title><xsl:value-of select="/rss/channel/title"/> — Canal RSS</title>
        <link rel="icon" type="image/x-icon" href="assets/favicon.ico"/>
        <link rel="icon" type="image/png" sizes="32x32" href="assets/favicon-32x32.png"/>
        <link rel="stylesheet" href="assets/style.css"/>
      </head>
      <body>
        <main class="container" style="padding:36px 20px 56px;max-width:860px;">
          <div class="hero-main" style="margin-bottom:24px;">
            <span class="hero-kicker">FEED RSS 2.0 · ACTUALIZACIÓN AUTOMÁTICA</span>
            <h1 style="font-size:30px;">Canal editorial <span>Maestro del Pixel</span></h1>
            <p class="lead" style="margin-bottom:14px;">
              Esta dirección está pensada para lectores RSS (Feedly, Inoreader, NetNewsWire) o agregadores, pero aquí puedes explorar los últimos 50 análisis publicados sin ver código XML.
            </p>
            <div style="display:flex;gap:10px;flex-wrap:wrap;">
              <a class="btn btn-primary btn-sm" href="index.html">&#8592; Volver a la portada</a>
              <a class="btn btn-amber btn-sm" href="estudios.html">Enviar un juego (Estudios)</a>
            </div>
          </div>
          <div style="display:flex;flex-direction:column;gap:12px;">
            <xsl:for-each select="/rss/channel/item">
              <article class="article-section" style="margin-bottom:0;padding:16px 20px;">
                <h2 style="font-size:17px;margin-bottom:6px;">
                  <a>
                    <xsl:attribute name="href"><xsl:value-of select="link"/></xsl:attribute>
                    <xsl:value-of select="title"/>
                  </a>
                </h2>
                <p style="font-size:13.5px;color:#cbd5e1;margin-bottom:0;"><xsl:value-of select="description"/></p>
              </article>
            </xsl:for-each>
          </div>
        </main>
      </body>
    </html>
  </xsl:template>
</xsl:stylesheet>
