"""
Script para baixar vídeos do TikTok sem a marca‑d'água, suportando múltiplas URLs de
um arquivo de texto e solicitando versão em alta definição por padrão.

Este módulo expõe a mesma funcionalidade básica do script original (download de
vídeos via API TikWM ou serviço SSSTik), mas adiciona as seguintes melhorias:

* Lista de URLs: além de aceitar uma única URL via ``--url``, o script pode
  receber um caminho para um arquivo de texto via ``--lista``. Esse arquivo
  deve conter uma URL de vídeo por linha. O script iterará sobre todas as
  entradas válidas e fará o download de cada vídeo.
* Saída personalizada: quando ``--lista`` é utilizado, o argumento ``--saida``
  é interpretado como diretório de destino. Os nomes dos arquivos são
  gerados automaticamente a partir do ID do vídeo ou de um índice sequencial.
  Se não for informado, os vídeos serão salvos no diretório atual com nomes
  padrão.
* HD por padrão: a opção ``--hd`` passa a ser verdadeira por padrão quando se
  utiliza o serviço TikWM. Isso significa que, quando possível, o link
  retornado pela API apontará para a versão em alta definição. Para
  desabilitar o modo HD, use ``--no-hd``.

Aviso legal: use este script apenas para vídeos próprios ou fins educacionais.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from typing import Iterable, Optional, Sequence

import requests
from bs4 import BeautifulSoup


def fetch_tikwm_data(video_url: str, hd: bool = True) -> dict:
    """Chama a API do TikWM e retorna o dicionário de dados.

    Args:
        video_url: URL completa do vídeo do TikTok.
        hd: Define se deve solicitar versão HD (True) ou SD (False).

    Returns:
        Um dicionário com os campos retornados pela API TikWM.

    Raises:
        RuntimeError: Se a requisição falhar ou se a API não retornar dados
            válidos.
    """
    api_url = "https://www.tikwm.com/api/"
    params = {"url": video_url, "hd": int(bool(hd))}
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/114.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(api_url, params=params, headers=headers, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"Falha ao acessar TikWM: status {resp.status_code}")
    data = resp.json()
    if data.get("code") != 0 or not data.get("data"):
        raise RuntimeError(f"TikWM não retornou dados: {data.get('msg')}")
    return data["data"]


def get_tikwm_download_url(video_url: str, hd: bool = True) -> str:
    """Obtém a URL do vídeo sem logo via TikWM (play ou hdplay).

    Args:
        video_url: URL do vídeo do TikTok.
        hd: Se verdadeiro, tenta retornar o link em alta definição.

    Returns:
        A URL direta do vídeo sem marca d'água.

    Raises:
        RuntimeError: Se a API não retornar um link de vídeo.
    """
    video_data = fetch_tikwm_data(video_url, hd=hd)
    # Quando hd=True e o campo "hdplay" estiver disponível, utilize-o; caso
    # contrário, use o campo "play".
    if hd and video_data.get("hdplay"):
        return video_data["hdplay"]
    if video_data.get("play"):
        return video_data["play"]
    raise RuntimeError("Resposta da API não contém link de vídeo.")


def get_ssstik_download_url(video_url: str, locale: str = "en") -> str:
    """Obtém o link de download via SSSTik.

    Args:
        video_url: URL completa do vídeo do TikTok.
        locale: Código de idioma para a página de download.

    Returns:
        A URL direta do vídeo sem marca d'água.

    Raises:
        RuntimeError: Se a requisição falhar ou se o link não for encontrado.
    """
    base_url = "https://ssstik.io/abc?url=dl"
    headers = {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/114.0.0.0 Safari/537.36"
        ),
    }
    # Primeiro, tenta extrair o token "tt" da página inicial para passar na
    # requisição POST. Caso não seja possível, utiliza uma string vazia.
    try:
        home_resp = requests.get("https://ssstik.io/", headers=headers, timeout=30)
        soup = BeautifulSoup(home_resp.content, "html.parser")
        token_input = soup.find("input", {"id": "token"})
        tt = token_input.get("value") if token_input else ""
    except Exception:
        tt = ""
    payload = {
        "id": video_url,
        "locale": locale,
        "tt": tt or "",
    }
    resp = requests.post(base_url, data=payload, headers=headers, timeout=30)
    if resp.status_code != 200:
        raise RuntimeError(f"Falha ao acessar SSSTik: status {resp.status_code}")
    soup = BeautifulSoup(resp.content, "html.parser")
    link = soup.find("a", string=re.compile("(?i)no watermark|without|sin marca"))
    if not link:
        raise RuntimeError("Não foi possível encontrar o link sem marca d'água.")
    return link.get("href")


def download_file(url: str, output_path: Path) -> None:
    """Baixa um arquivo binário da URL e salva em ``output_path``.

    Args:
        url: URL da qual baixar o arquivo.
        output_path: Caminho de destino (inclui o nome do arquivo).

    Raises:
        RuntimeError: Se a resposta de download não for bem sucedida.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/114.0.0.0 Safari/537.36"
        ),
    }
    with requests.get(url, headers=headers, stream=True, timeout=60) as r:
        if r.status_code != 200:
            raise RuntimeError(f"Falha no download: status {r.status_code}")
        # Garante que o diretório de destino existe
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)


def derive_output_name(url: str, index: int = 0) -> str:
    """Gera um nome de arquivo padrão baseado na URL do TikTok.

    Extrai dígitos consecutivos do caminho da URL (quando presentes) para usar
    como identificador. Se nenhum número for encontrado, utiliza o prefixo
    ``video``. Quando ``index > 0``, acrescenta o índice ao nome para evitar
    colisões ao baixar múltiplos vídeos.

    Args:
        url: URL do vídeo do TikTok.
        index: Índice (baseado em zero) da URL na lista; se maior que zero,
            será adicionado ao nome.

    Returns:
        Nome de arquivo sugerido (sem diretório) com extensão ".mp4".
    """
    match = re.search(r"/(\d+)(?:[/?]|$)", url)
    base_name = match.group(1) if match else "video"
    if index > 0:
        base_name = f"{base_name}_{index+1}"
    return f"tiktok_{base_name}.mp4"


def iter_urls_from_args(url: Optional[str], lista_path: Optional[str]) -> Iterable[str]:
    """Obtém um iterável de URLs a partir dos argumentos fornecidos.

    Se ``url`` for informado, retorna um iterável contendo apenas essa URL.
    Se ``lista_path`` for informado, lê o arquivo de texto correspondente e
    retorna todas as linhas não vazias, ignorando espaços em branco adicionais.

    Args:
        url: URL individual fornecida via linha de comando.
        lista_path: Caminho de arquivo contendo múltiplas URLs, uma por linha.

    Yields:
        Cada URL válida obtida.

    Raises:
        FileNotFoundError: Se ``lista_path`` apontar para um arquivo inexistente.
    """
    if url:
        yield url
    if lista_path:
        with open(lista_path, "r", encoding="utf-8") as fh:
            for line in fh:
                u = line.strip()
                if not u:
                    continue
                yield u


def determine_output_path(
    base_output: Optional[str], url: str, multiple: bool, index: int
) -> Path:
    """Determina o caminho do arquivo de saída para cada vídeo.

    Quando ``multiple`` é True (ou seja, foram fornecidas várias URLs),
    ``base_output`` é tratado como diretório. O nome do arquivo é derivado
    automaticamente usando ``derive_output_name``.

    Args:
        base_output: Caminho passado via ``--saida`` (pode ser None).
        url: URL do vídeo atual, para gerar nome padrão.
        multiple: Indica se há mais de uma URL a ser processada.
        index: Posição do vídeo na lista (0-indexado).

    Returns:
        Instância de ``Path`` representando o destino final do arquivo.
    """
    if base_output:
        out_path = Path(base_output)
        if multiple:
            # Interpreta base_output como diretório (mesmo que a string não
            # termine com uma barra) quando houver múltiplos vídeos.
            out_dir = out_path if out_path.is_dir() or base_output.endswith(os.sep) else out_path.parent
            file_name = derive_output_name(url, index)
            return out_dir / file_name
        # Único vídeo: se base_output for diretório, gere nome automático.
        if out_path.is_dir() or base_output.endswith(os.sep):
            file_name = derive_output_name(url, index)
            return out_path / file_name
        # Caso seja um arquivo, use como está (ou anexe índice se múltiplos)
        # mas como multiple=False aqui, apenas retorna o caminho fornecido.
        return out_path
    # Sem base_output: gera nome no diretório atual
    file_name = derive_output_name(url, index if multiple else 0)
    return Path(file_name)


def download_tiktok_videos(urls: Sequence[str], args: argparse.Namespace) -> int:
    """Realiza o download de uma ou várias URLs do TikTok conforme os argumentos.

    Args:
        urls: Sequência de URLs a serem baixadas.
        args: Espaço de argumentos do ``argparse``.

    Returns:
        0 em caso de sucesso absoluto, 1 se pelo menos um download falhar.
    """
    had_error = False
    multiple = len(urls) > 1
    for idx, url in enumerate(urls):
        try:
            if args.metodo == "tikwm":
                download_link = get_tikwm_download_url(url, hd=args.hd)
            else:
                download_link = get_ssstik_download_url(url, locale="en")
            output_path = determine_output_path(args.saida, url, multiple, idx)
            print(f"Baixando {url} para {output_path}...")
            download_file(download_link, output_path)
            print(f"Download concluído: {output_path}\n")
        except Exception as exc:
            had_error = True
            print(f"Erro ao baixar {url}: {exc}\n")
    return 1 if had_error else 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Baixar vídeos do TikTok sem marca-d'água. Pode aceitar uma única URL "
            "via --url ou um arquivo com várias URLs via --lista."
        )
    )
    parser.add_argument("--url", help="URL do vídeo do TikTok")
    parser.add_argument(
        "--lista",
        help=(
            "Caminho para arquivo .txt contendo URLs, uma por linha. "
            "Se fornecido, todas as URLs do arquivo serão processadas."
        ),
    )
    parser.add_argument(
        "--saida",
        help=(
            "Caminho de saída. Para múltiplas URLs, será tratado como diretório; "
            "para uma URL, pode ser um nome de arquivo ou diretório."
        ),
    )
    parser.add_argument(
        "--metodo",
        choices=["tikwm", "ssstik"],
        default="tikwm",
        help="Serviço a utilizar: 'tikwm' (padrão) ou 'ssstik'",
    )
    # Por padrão, hd=True. O usuário pode desativar passando --no-hd.
    parser.add_argument(
        "--hd",
        dest="hd",
        action="store_true",
        default=True,
        help="(TikWM) Solicita a versão em alta definição se disponível (padrão: on)",
    )
    parser.add_argument(
        "--no-hd",
        dest="hd",
        action="store_false",
        help="(TikWM) Desabilita solicitação de alta definição",
    )
    args = parser.parse_args(argv)

    # Verifica se pelo menos uma fonte de URL foi fornecida
    if not args.url and not args.lista:
        parser.error("É necessário fornecer uma URL (--url) ou um arquivo (--lista).")

    try:
        urls = list(iter_urls_from_args(args.url, args.lista))
        return download_tiktok_videos(urls, args)
    except Exception as exc:
        print(f"Erro: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())