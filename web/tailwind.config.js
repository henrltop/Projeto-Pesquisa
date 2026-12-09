// Gera static/css/tailwind.css (reset + so as classes usadas), substituindo o
// CDN do Tailwind (nao recomendado em producao). Mesma versao que o CDN servia: 3.4.17.
//
// Para gerar de novo depois de usar classes novas nos templates (a partir de web/):
//   curl -sSLo /tmp/tailwindcss https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-linux-x64
//   echo "7d24f7fa191d2193b78cd5f5a42a6093e14409521908529f42d80b11fde1f1d4  /tmp/tailwindcss" | sha256sum -c
//   chmod +x /tmp/tailwindcss
//   /tmp/tailwindcss -c tailwind.config.js -o static/css/tailwind.css --minify
// (o executavel fica em /tmp e nao vai para o repositorio)
module.exports = {
  content: ["./templates/**/*.html", "./static/js/**/*.js"],
  theme: { extend: {} },
  plugins: [],
};
