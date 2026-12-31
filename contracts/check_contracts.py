"""Verificações estruturais v1 sem dependências. Não substituem um validador OpenAPI."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INTERNAL = {
    "authorizeCollection": ("/internal/collections/{collectionId}/authorization",
                            [{"service": [], "delegatedSession": []}]),
    "validateSource": ("/internal/collections/{collectionId}/sources/validate",
                       [{"service": []}]),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Chaves JSON duplicadas")
    return result


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8-sig"),
                      object_pairs_hook=unique_object)


def check_refs(document, node):
    if isinstance(node, list):
        for child in node:
            check_refs(document, child)
    elif isinstance(node, dict):
        if "$ref" in node:
            ref = node["$ref"]
            require(ref.startswith("#/"), f"Referência externa: {ref}")
            target = document
            for key in ref[2:].split("/"):
                require(key in target, f"Referência inválida: {ref}")
                target = target[key]
        for child in node.values():
            check_refs(document, child)


def check_security(service, doc):
    schemes = doc["components"]["securitySchemes"]
    for name, scheme in schemes.items():
        require(isinstance(scheme.get("description", ""), str), f"Descrição inválida: {name}")
    cookie = schemes["session"]
    require(doc["security"] == [{"session": []}] and cookie["type"] == "apiKey"
            and cookie["in"] == "cookie" and cookie["name"] == "gaplab_session"
            and "SameSite=Lax" in cookie["description"], f"Cookie inválido: {service}")
    bearer = schemes["service"]
    require(bearer["type"] == "http" and bearer["scheme"] == "bearer", "Credencial interna")
    if service == "study":
        delegated = schemes["delegatedSession"]
        require(delegated["type"] == "apiKey" and delegated["in"] == "header"
                and delegated["name"] == "X-Delegated-Session", "Sessão delegada")
    origin = doc["components"]["parameters"]["Origin"]
    require(origin["name"] == "Origin" and origin["in"] == "header"
            and origin["required"] is True, f"Origin obrigatório: {service}")


def check_operation(path, method, op):
    name = op["operationId"]
    params = op.get("parameters", [])
    keys = [p["name"] for p in params if p.get("in") == "path" and p.get("required")]
    require(sorted(keys) == sorted(re.findall(r"{(\w+)}", path)), f"Parâmetros: {name}")
    if name in INTERNAL:
        route, security = INTERNAL[name]
        require(path == route and method == "post" and op["security"] == security,
                f"Autorização interna: {name}")
    else:
        require(not path.startswith("/internal/"), f"Rota interna inesperada: {path}")
        if name == "startDemo":
            require(op["security"] == [] and path == "/demo-sessions" and method == "post",
                    "Início da demo")
        else:
            require("security" not in op, f"Sessão não herdada: {name}")
        if method not in ("get", "head", "options"):
            require({"$ref": "#/components/parameters/Origin"} in params, f"CSRF: {name}")
    errors = {"400", "401", "403", "404", "429", "500", "503"}
    if name in ("createExerciseVersion", "getChunk", "submitAttempt", "validateSource",
                "renameMaterial", "moveMaterial", "duplicateMaterial"):
        errors.add("409")
    if name == "uploadMaterial":
        errors.update(("413", "415", "422"))
    for code in errors:
        require(op["responses"].get(code, {}).get("$ref") == "#/components/responses/Error" + code,
                f"Resposta {code} ausente ou incompatível: {name}")


def check_http():
    operations = {}
    schemas = {}
    for service in ("study", "knowledge"):
        doc = load(f"http/v1/{service}.openapi.json")
        require(doc["openapi"] == "3.1.0" and doc["servers"][0]["url"] == f"/{service}/v1",
                f"Versão: {service}")
        check_refs(doc, doc)
        check_security(service, doc)
        schemas[service] = doc["components"]["schemas"]
        for path, methods in doc["paths"].items():
            for method, op in methods.items():
                name = op["operationId"]
                require(name and name not in operations, f"Operação duplicada: {name}")
                operations[name] = op
                check_operation(path, method, op)
    for name in ("Error", "Source"):
        require(schemas["study"][name] == schemas["knowledge"][name], f"Divergência: {name}")
    require(len(operations) == 30, "Esperadas 30 operações")
    authorize = operations["authorizeCollection"]
    request = authorize["requestBody"]["content"]["application/json"]["schema"]
    require(authorize["requestBody"]["required"] is True
            and {"action", "interactionId", "activity"} <= set(request["required"])
            and set(request["properties"]["action"]["enum"]) == {"READ", "UPLOAD", "DELETE"}
            and request["properties"]["interactionId"]["format"] == "uuid"
            and set(request["properties"]["activity"]["enum"]) == {"USER", "BACKGROUND"},
            "Identificação da interação delegada")
    auth = authorize["responses"]
    require("204" not in auth and auth["200"]["content"]["application/json"]["schema"]
            == {"$ref": "#/components/schemas/CollectionAuthorization"}, "Retorno da autorização")
    grant = schemas["study"]["CollectionAuthorization"]
    require({"ownerId", "expiresAt"} <= set(grant["required"])
            and grant["properties"]["ownerId"]["format"] == "uuid"
            and grant["properties"]["expiresAt"]["format"] == "date-time", "Identidade e expiração")
    source = operations["validateSource"]
    body = source["requestBody"]
    require(body["required"] and body["content"]["application/json"]["schema"]
            == {"$ref": "#/components/schemas/Source"}, "Referência interna")
    require("content" not in source["responses"]["204"], "Validação não deve retornar texto")
    cookie = operations["startDemo"]["responses"]["201"]["headers"]["Set-Cookie"]
    require("SameSite=Lax" in cookie["description"], "Cookie da demo")
    end_cookie = operations["endSession"]["responses"]["204"]["headers"]["Set-Cookie"]
    require(end_cookie["required"] and "Max-Age=0" in end_cookie["description"] and "Path=/" in end_cookie["description"],
            "Limpeza de cookie em endSession")
    require(schemas["study"]["Error"] == schemas["knowledge"]["Error"], "Schema Error divergente entre APIs")
    require(operations["uploadMaterial"]["responses"]["202"]["headers"]["Location"]["required"],
            "Location ausente")
    require(any(p.get("name") == "Idempotency-Key" and p["in"] == "header" and p["required"]
                for p in operations["submitAttempt"]["parameters"]), "Chave de idempotência")
    print(f"HTTP: {len(operations)} operações, referências, segurança e respostas verificadas.")


def check_messages():
    schema = load("rabbitmq/v1/message.schema.json")
    examples = load("rabbitmq/v1/examples.json")
    check_refs(schema, schema)
    variants = {v["properties"]["type"]["const"]: v["properties"]["payload"]
                for v in schema["oneOf"]}
    require(len(variants) == len(examples) == 5 and set(variants) == {e["type"] for e in examples},
            "Exemplo ausente ou repetido")
    for event in examples:
        payload = event["payload"]
        require(set(event) == set(schema["required"]) and event["schemaVersion"] == 1,
                f"Envelope: {event['type']}")
        require(set(payload) == set(variants[event["type"]]["required"])
                and event["aggregate"]["materialId"] == payload["materialId"],
                f"Payload: {event['type']}")
    print("RabbitMQ: estrutura dos cinco exemplos conferida.")


if __name__ == "__main__":
    try:
        check_http()
        check_messages()
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        sys.exit(f"Falha de contrato: {error}")
