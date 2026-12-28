# Agentes fora da rede

O agente tenta primeiro o monitor na rede local. Se não alcançar, usa o endereço externo definido em **Ajustes > Rede**.

O caminho recomendado é um túnel com domínio próprio, como o Cloudflare Tunnel:

1. Crie um túnel no computador do monitor apontando para `http://localhost:8080`, limitado ao caminho `api/agente`.
2. Em **Ajustes > Rede**, informe o endereço, por exemplo `https://monitor.exemplo.com.br`.
3. Gere um novo `agente.json` em **Computadores** e reinstale o agente no notebook.

Pelo túnel, o monitor só responde aos agentes com chave válida. O portal não abre por ele, mesmo que o caminho não seja limitado.

Não redirecione as portas 8080 ou 8443 no roteador.
