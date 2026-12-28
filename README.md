# Monitor de Rede

[![Testes](https://github.com/klingermachado/monitor-rede/actions/workflows/testes.yml/badge.svg)](https://github.com/klingermachado/monitor-rede/actions/workflows/testes.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-2467ab)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-2467ab)](LICENSE)

Quem está na minha rede, e a internet está boa? O Monitor de Rede responde às duas perguntas em um portal que roda no seu computador, para casa e pequena empresa.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/imagens/portal-escuro.png">
  <img alt="Portal com o estado da internet, o consumo e a lista de aparelhos conectados" src="docs/imagens/portal-claro.png">
</picture>

As imagens usam dados fictícios.

## O que ele faz

| | |
|---|---|
| **Aparelhos** | Lista o que está conectado, com nome, tipo, fabricante e histórico. Avisa quando aparece um aparelho novo. |
| **Internet** | Registra quedas, falhas e tempo de resposta, e indica se a origem provável é a operadora ou a rede local. |
| **Vigiados** | Avisa quando um servidor, uma impressora ou um caixa sai da rede. |
| **Segurança** | Alerta sobre acesso remoto, conexão vinda da internet, antivírus desligado, varredura e roteador falso, sempre com o que fazer. |
| **Relatório** | Reúne 7 ou 30 dias em uma página pronta para imprimir ou salvar em PDF. |
| **Celular** | Envia avisos pelo Telegram e abre o portal no navegador do telefone. |

## Instalar no Windows

1. Baixe `MonitorRede-windows.zip` na [página de versões](https://github.com/klingermachado/monitor-rede/releases/latest) e extraia tudo.
2. Clique com o botão direito em `INSTALAR.bat` e escolha **Executar como administrador**.
3. O navegador abre em `http://127.0.0.1:8080`. Crie sua senha.

O monitor passa a ligar junto com o computador. Os programas não têm assinatura digital, então o Windows pode mostrar um aviso. Compare o arquivo com `SHA256SUMS.txt`, na mesma página.

<details>
<summary>Usar com Python, no Windows ou no Linux</summary>

```bash
git clone https://github.com/klingermachado/monitor-rede.git
cd monitor-rede
python -m pip install .
monitor-rede
```

Para ver o portal com dados fictícios, sem tocar na sua rede: `monitor-rede --demo`.

No Linux, a leitura do tráfego precisa de `sudo`. Sem ele, o monitor funciona no modo básico.

</details>

## O que aparece em cada situação

Em uma rede comum, um computador só enxerga o próprio tráfego. Por isso, o consumo dos outros depende de como você instala:

| Você quer ver | Só o monitor | Com agente no computador | Com porta espelhada no switch |
|---|:---:|:---:|:---:|
| Aparelhos conectados | sim | sim | sim |
| Quedas e qualidade da internet | sim | sim | sim |
| Consumo deste computador | sim | sim | sim |
| Consumo de outros computadores | não | sim | sim |
| Consumo de celulares, TVs e impressoras | não | não | sim |
| Antivírus e programas conectados | não | sim | não |

Com porta espelhada, instale também o [Npcap](https://npcap.com) no Windows. Sem ele, o monitor usa o modo básico, que não precisa de nada extra.

Para instalar o agente, ligue **Ajustes > Abrir o portal em outros aparelhos da rede** e siga a seção **Computadores**. Há um guia para [notebooks fora da rede](docs/agentes-fora-da-rede.md).

## Privacidade

- Os dados ficam no seu computador. Não há cadastro nem servidor nosso.
- O registro de sites vem desligado. Para ligar, o portal pede a confirmação de que as pessoas foram avisadas. Ao desligar, ele apaga o que foi registrado.
- Você define por quantos dias guardar os sites e o histórico.
- O monitor faz contato com a internet para medir a conexão (1.1.1.1, 8.8.8.8 e 9.9.9.9), baixar uma [lista pública de sites suspeitos](https://phishunt.io) e enviar avisos ao Telegram, se você configurar.

Use apenas em redes suas ou que você tenha autorização para administrar. Em empresa, a LGPD se aplica: avise a equipe por escrito e procure orientação jurídica.

## Limites

- O monitor mostra e avisa, mas não bloqueia sites nem aparelhos.
- Celulares trocam de endereço MAC por privacidade e podem aparecer como novos.
- O nome do site aparece, nunca a página ou o conteúdo. DNS seguro e novas formas de HTTPS escondem parte dos sites.
- Um alerta é um motivo para olhar, não uma prova. Listas públicas podem errar.
- Redes com mais de 1.024 endereços são varridas só na faixa do computador.

## Problemas comuns

| Problema | Solução |
|---|---|
| Esqueci a senha | Abra o Prompt de Comando como administrador e rode `"C:\Program Files\MonitorRede\MonitorRede.exe" --redefinir-senha` |
| A porta 8080 está ocupada | Rode com `--porta 8090` |
| O celular não abre o portal | Use o endereço `https://` mostrado em **Ajustes** e confira se o celular está no mesmo Wi-Fi |
| O monitor escolheu a placa errada | Veja as opções com `--listar` e escolha com `--placa` |

## Como funciona

```mermaid
flowchart LR
    A[Agentes nos computadores] -->|HTTPS| M
    R[Rede local] -->|varredura e captura| M[Monitor]
    I[Internet] -->|medição| M
    M --> B[(SQLite)]
    M --> P[Portal]
    M --> T[Telegram]
```

Python, Flask, Scapy e SQLite. Para desenvolver:

```bash
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

As medidas de proteção e o canal para relatar falhas estão em [SECURITY.md](SECURITY.md).

## Licença

[MIT](LICENSE). Criado por Klinger M. Henrique.
