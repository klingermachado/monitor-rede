const form = document.querySelector("#formEntrada");
form?.addEventListener("submit", async e => {
  e.preventDefault();
  const dados = Object.fromEntries(new FormData(form)), falha = document.querySelector("#falha");
  falha.textContent = "";
  if ("repetir" in dados && dados.repetir !== dados.senha) { falha.textContent = "As senhas não são iguais."; return; }
  const botao = form.querySelector("button");
  botao.disabled = true;
  try {
    const r = await fetch(form.dataset.rota, {method: "POST", headers: {"Content-Type": "application/json", "X-Monitor": "1"}, body: JSON.stringify(dados)});
    if (r.ok) { location.reload(); return; }
    falha.textContent = (await r.json()).erro;
  } catch { falha.textContent = "O monitor não respondeu. Confira se ele está aberto."; }
  botao.disabled = false;
});
