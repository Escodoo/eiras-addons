# Manual de uso das preventivas da frota

No Odoo 16, a tela **Preventivas** mostra a última leitura de cada veículo acompanhado,
o marco da próxima revisão e quanto falta para chegar a ele. O gestor de Frota pode
abrir a ordem de serviço (OS) pela própria tela. O plano define se o acompanhamento é
por quilometragem ou por horas de uso.

## Preparar o plano e o veículo

Use uma conta com perfil **Administrador** no aplicativo Frota. Para abrir a OS, a
empresa do veículo precisa ter uma equipe cadastrada em **Manutenção → Configuração →
Equipes de Manutenção**. Uma equipe sem empresa também pode ser usada.

1. Em **Frota → Configuração → Planos de preventiva**, abra o plano que corresponde ao
   veículo. Os planos da EIRAS já vêm com os intervalos e as listas de serviços.

   | Plano              | Intervalos                  |
   | ------------------ | --------------------------- |
   | Veículos leves     | 10.000, 20.000 e 60.000 km  |
   | Utilitários médios | 10.000, 20.000 e 60.000 km  |
   | Veículos pesados   | 20.000, 60.000 e 100.000 km |
   | Linha amarela      | 500, 1.000 e 5.000 h        |

   Se precisar cadastrar outro plano, informe o nome, a unidade, a **Antecedência do
   alerta** e a **Margem de tolerância**. Em **Ciclos de manutenção**, cadastre o nome e
   o intervalo de cada ciclo e escreva um serviço por linha na **Lista de serviços**. O
   plano precisa ter pelo menos um ciclo para aparecer na seleção.

2. Acesse **Frota → Configuração → Modelos → Categorias**. Abra a categoria do modelo do
   veículo, selecione o **Plano de preventiva** e salve. Para usar outro plano em um
   único veículo, preencha **Plano específico do veículo** no registro da preventiva.

3. Em **Frota → Odometers**, registre a data, o veículo e o valor lido no instrumento.
   Em um plano por horas, lance nesse mesmo menu o número do horímetro. Para um plano em
   quilômetros, confira se a unidade do odômetro do veículo está em km.

4. Em **Frota → Preventivas**, clique em **Novo**, selecione o veículo e preencha
   **Marco inicial da revisão**. Informe a primeira revisão pendente, conforme o
   histórico do veículo. Se a de 50.000 km já foi feita e a próxima é a de 60.000 km,
   informe 60.000. Salve e confira o **Plano**, a **Leitura atual**, a **Próxima
   revisão** e os **Ciclos da próxima revisão**. Escolha um marco previsto no plano para
   que a OS traga a lista de serviços. Cada veículo tem um único registro de preventiva.

## Acompanhar a próxima revisão

O **Saldo para revisão** é a diferença entre a próxima revisão e a última leitura por
data. Em um veículo com revisão marcada para 60.000 km, as margens de 2.000 km de
antecedência e 1.000 km de tolerância do plano **Veículos leves** funcionam assim.

| Situação         | Leitura ou condição                                       |
| ---------------- | --------------------------------------------------------- |
| OK               | Abaixo de 58.000 km.                                      |
| Programar parada | De 58.000 km até antes de 60.000 km.                      |
| Tolerância       | De 60.000 a 61.000 km, inclusive.                         |
| Vencida          | Acima de 61.000 km.                                       |
| Sem dados        | Falta o plano, um marco válido ou uma leitura compatível. |

Use o filtro **Requer atenção** para ver as revisões a programar, em tolerância ou
vencidas. Quando uma delas entra nessas situações, o Odoo cria uma atividade para o
gestor de Frota do veículo na próxima atualização automática. Para encaminhar o alerta a
outro gestor, use **Responsável específico pelo alerta** no registro da preventiva.

## Abrir e concluir uma OS

1. Em **Frota → Preventivas**, abra o registro do veículo e clique em **Abrir OS
   preventiva**.
2. Confira o veículo, o plano e o **Marco da revisão**. A descrição reúne os serviços
   dos ciclos que coincidem naquele marco e lista uma só vez os itens repetidos. Para um
   item marcado com `[T]`, consulte o prazo de troca no manual do fabricante.
3. Quando a equipe terminar o serviço, mova a OS para **Reparado**. Volte à preventiva
   do veículo e confira a nova **Próxima revisão**. O Odoo usa o marco concluído para
   encontrar o próximo dos ciclos do plano. As OS anteriores ficam na aba **Ordens de
   manutenção**.

Se já houver uma OS aberta, **Abrir OS preventiva** leva à ordem em andamento. Uma OS
cancelada ou em **Sucata** mantém a revisão pendente. Para retomar uma OS cancelada,
abra a ordem existente e clique em **Reabertura de chamado**. Só um gestor de Frota pode
reabrir uma OS já concluída, movendo-a para uma etapa aberta. Se o Odoo avisar que já
existe uma OS mais nova para o mesmo plano e marco, use a mais nova.

Se precisar corrigir o **Marco inicial da revisão**, conclua ou cancele a OS aberta
antes de mudar o campo. Ao salvar um novo valor, o cálculo recomeça nesse marco e as
ordens anteriores continuam no histórico. Se trocar de unidade, por exemplo de
quilômetros para horas, confira a leitura registrada para o novo plano e informe um novo
marco na unidade correspondente.

## Testar no RunBot

Use uma base de teste do PR com o módulo de preventivas instalado e um veículo ativo de
teste, sem acompanhamento de preventiva anterior.

1. Vincule **Veículos leves** à categoria do modelo, registre uma leitura de **59.900
   km** e crie a preventiva com **Marco inicial da revisão** de **60.000 km**.
2. Confira **Programar parada**, saldo de **100 km** e os ciclos **Básica**,
   **Intermediária** e **Maior**.
3. Clique em **Abrir OS preventiva**. A ordem deve mostrar o marco de **60.000 km** e a
   lista de serviços dos três ciclos. Volte à preventiva e clique no mesmo botão. Você
   deve cair na mesma OS.
4. Marque a ordem como **Reparado**. Na preventiva, a próxima revisão deve passar para
   **70.000 km**, com o ciclo **Básica**. Se a leitura continuar em 59.900 km, o saldo
   será de **10.100 km** e a situação passará a **OK**.

Para testar por horas, use outro veículo de teste com o plano **Linha amarela**, leitura
de **4.960 h** e marco inicial de **5.000 h**. Antes da OS, a situação deve ser
**Programar parada**, com saldo de **40 h**. Ao mover a OS de 5.000 h para **Reparado**,
confira se o próximo marco passou para **5.500 h**.

Se aparecer **Sem dados**, abra a preventiva e confira o plano, o marco e a última
leitura lançada para o veículo. Se o botão **Abrir OS preventiva** estiver ausente,
confira o perfil de Frota. O usuário comum pode consultar apenas os registros dos
veículos em que está cadastrado como motorista. Se o botão aparecer, mas o Odoo pedir
uma equipe de manutenção, verifique o cadastro da equipe para a empresa do veículo ou
use uma equipe sem empresa.
