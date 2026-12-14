import pyvisa
import csv
import time
from datetime import datetime
from pathlib import Path


CSV_FILE = Path("medidas_pk2pk.csv")
INTERVALO_ENTRE_MEDIDAS = 0.2  # segundos
TIMEOUT_AQUISICAO = 30         # segundos


def write_cmd(scope, cmd):
    scope.write(cmd)


def query_cmd(scope, cmd):
    return scope.query(cmd).strip()


def salvar_csv(valor_pk2pk, unidade="V"):
    arquivo_existe = CSV_FILE.exists()

    with open(CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        if not arquivo_existe:
            writer.writerow(["data_hora", "medida", "valor", "unidade"])

        writer.writerow([
            datetime.now().isoformat(timespec="seconds"),
            "Vpp_CH1",
            valor_pk2pk,
            unidade
        ])


def esperar_osciloscopio_pronto(scope, timeout_s=30):
    inicio = time.time()

    while True:
        estado = query_cmd(scope, "ACQUIRE:STATE?")

        if estado == "0":
            return True

        if time.time() - inicio > timeout_s:
            return False

        time.sleep(0.1)


def configurar_osciloscopio(scope):
    write_cmd(scope, "*CLS")
    write_cmd(scope, "HEADER OFF")

    write_cmd(scope, "SELECT:CH1 ON")

    write_cmd(scope, "ACQUIRE:MODE SAMPLE")
    write_cmd(scope, "ACQUIRE:STOPAFTER SEQUENCE")

    write_cmd(scope, "MEASU:IMM:SOURCE CH1")
    write_cmd(scope, "MEASU:IMM:TYPE PK2PK")


def main():
    rm = pyvisa.ResourceManager("@py")

    resources = rm.list_resources()

    print("Recursos encontrados:")
    print(resources)

    if not resources:
        print("Nenhum instrumento encontrado.")
        return

    scope = rm.open_resource(resources[0])
    scope.timeout = 10000
    scope.write_termination = "\n"
    scope.read_termination = "\n"

    print("Usando:", resources[0])

    try:
        idn = query_cmd(scope, "*IDN?")
        print("Instrumento:", idn)

        configurar_osciloscopio(scope)

        print("\nIniciando medições indefinidamente.")
        print("Pressione Ctrl + C para parar.\n")

        contador = 0

        while True:
            contador += 1

            print(f"Medida #{contador}")

            # Inicia uma aquisição única
            write_cmd(scope, "ACQUIRE:STATE ON")

            # Se você quiser forçar trigger para teste, descomente:
            # write_cmd(scope, "TRIGGER FORCE")

            pronto = esperar_osciloscopio_pronto(scope, timeout_s=TIMEOUT_AQUISICAO)

            if not pronto:
                print("Timeout esperando aquisição. Pulando esta medida.")
                print("Verifique o trigger ou aumente TIMEOUT_AQUISICAO.\n")
                continue

            valor_str = query_cmd(scope, "MEASU:IMM:VAL?")

            try:
                valor_pk2pk = float(valor_str)
            except ValueError:
                print("Resposta inválida:", valor_str)
                print()
                continue

            data_hora = datetime.now().isoformat(timespec="seconds")

            print(f"{data_hora} | Vpp CH1 = {valor_pk2pk:.6g} V")

            salvar_csv(valor_pk2pk, unidade="V")

            print(f"Salvo em: {CSV_FILE.resolve()}")
            print()

            time.sleep(INTERVALO_ENTRE_MEDIDAS)

    except KeyboardInterrupt:
        print("\nMedição interrompida pelo usuário.")

    finally:
        try:
            scope.close()
        except Exception:
            pass

        try:
            rm.close()
        except Exception:
            pass

        print("Conexão encerrada.")


if __name__ == "__main__":
    main()