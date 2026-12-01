"use strict";

const painel = document.querySelector("dialog[data-painel]");

if (painel && typeof painel.showModal === "function") {
  painel.removeAttribute("open");
  painel.showModal();

  const foco = painel.querySelector('[aria-invalid="true"]') ||
    painel.querySelector("[data-foco-inicial]");
  foco?.focus();

  painel.addEventListener("cancel", (evento) => {
    evento.preventDefault();
    const fechar = painel.querySelector("[data-fechar]");
    window.location.assign(fechar.href);
  });
}

const formulario = document.querySelector("[data-confirmar]");

if (formulario) {
  const botao = formulario.querySelector("[data-enviar]");
  const rotulo = botao.textContent;

  formulario.addEventListener("submit", (evento) => {
    if (formulario.getAttribute("aria-busy") === "true") {
      evento.preventDefault();
      return;
    }

    if (evento.submitter?.name === "editar") {
      return;
    }

    formulario.setAttribute("aria-busy", "true");
    botao.disabled = true;
    botao.textContent = "Confirmando…";
  });

  window.addEventListener("pageshow", () => {
    formulario.removeAttribute("aria-busy");
    botao.disabled = false;
    botao.textContent = rotulo;
  });
}

const saldoConta = document.querySelector("[data-saldo-conta]");

if (saldoConta) {
  const preferenciaConta = saldoConta.parentElement.querySelector("select");
  const opcoes = document.querySelectorAll("[data-saldos] [data-id]");
  const saldos = new Map(Array.from(opcoes, (opcao) => [opcao.dataset.id, opcao.dataset.saldo]));

  function mostrarSaldo() {
    const saldo = saldos.get(preferenciaConta.value);
    saldoConta.hidden = saldo === undefined;
    saldoConta.textContent = saldo === undefined ? "" : `Saldo disponível de ${saldo}`;
  }

  preferenciaConta.addEventListener("change", mostrarSaldo);
  mostrarSaldo();
}
