"""Palavras e frases que o gerador combina. Tudo escrito à mão; nenhum dado pessoal.

Os assuntos que só aparecem na prova (prova/itens) ficam de fora de propósito:
se o modelo acertar lá, é porque generalizou. tests/test_treino.py confere.
"""

EVENTOS = """dentista|médico|academia|fisioterapia|psicóloga|nutricionista|dermatologista|ortopedista|pediatra do Lucas|
exame de sangue|ultrassom|vacina da gripe|limpeza de pele|manicure|barbeiro|massagem|pilates|natação|corrida no parque|
aula de violão|aula de espanhol|aula de direção|aula de dança|aula particular de matemática|prova de química|prova de cálculo|
apresentação do TCC|entrega do trabalho de história|seminário de biologia|grupo de estudos|monitoria de física|reunião de condomínio|
reunião com a diretoria|reunião com o cliente|reunião com a Paula|reunião do projeto|reunião com o orientador|daily do time|
call com a Fernanda|call com o fornecedor|treinamento da equipe|avaliação de desempenho|visita do técnico da internet|
visita ao apartamento|vistoria do carro|troca de óleo|revisão da moto|lavar o carro|banho do cachorro|veterinário da Mel|
almoço com a minha mãe|almoço de família|jantar com o Bruno|jantar de aniversário|café com a Júlia|happy hour do trabalho|
cinema com a Larissa|show do Skank|teatro|peça da escola|festa da Bia|casamento da Camila|batizado do Theo|formatura da Marina|
chá de bebê da Renata|missa|ensaio da banda|ensaio do coral|jogo do Flamengo|vôlei na praia|trilha com o grupo|pescaria|
pagar o aluguel|pagar o cartão|buscar o Rafa na escola|levar o Tom ao aeroporto|pegar a encomenda|renovar a CNH|
tirar o passaporte|ir ao cartório|entregar os documentos|ligar para o banco|ligar para a vovó|comprar o presente da Lia|
regar as plantas|tomar o remédio|consulta de rotina|consulta com a ginecologista|consulta com o neurologista|
sessão de terapia|check-up|cirurgia do joelho|entrega do sofá|mudança|faxina|reunião da igreja|plantão|entrevista na Vale|
prova do concurso|live no canal|gravação do podcast|sessão de fotos|degustação|feira de profissões|palestra de segurança""".replace("\n", "").split("|")

DIAS = """hoje|amanhã|depois de amanhã|segunda|terça|quarta|quinta|sexta|sábado|domingo|segunda-feira|terça-feira|quarta-feira|
quinta-feira|sexta-feira|segunda que vem|na próxima terça|quinta que vem|dia 5|dia 12|dia 20|dia 28|dia 3 de março|dia 15 de abril|
dia 10/02|em 18/05|daqui a 2 dias|daqui a uma semana|daqui a 10 dias|no sábado que vem|no domingo|na sexta|na quarta""".replace("\n", "").split("|")

HORAS = """às 7h|às 8h|às 8h30|às 9h|às 9:30|às 10|às 10h|às 10h15|às 11h|ao meio-dia|às 13h|às 13:45|às 14h|às 14h30|às 15h|
às 15:30|às 16h|às 16h45|às 17h|às 18h|às 18h30|às 19h|às 19:30|às 20h|às 21h|às 22h|às 3 da tarde|às 8 da noite|às 9 da manhã|
de manhã às 8|das 14h às 16h|das 9 às 11h|14h|19h30""".replace("\n", "").split("|")

CRIAR = """marca {e} {d} {h}|marcar {e} {d} {h}|marque {e} {d} {h}|agenda {e} {d} {h}|agende {e} para {d} {h}|agendar {e} {d} {h}|
coloca {e} na agenda {d} {h}|põe {e} na agenda {d} {h}|bota {e} na minha agenda {d} {h}|anota aí: {e} {d} {h}|anota {e} {d} {h}|
cria um evento {e} {d} {h}|cria um compromisso: {e}, {d} {h}|adiciona {e} {d} {h}|adiciona na agenda {e} {d} {h}|
me lembra de {e} {d} {h}|lembrete: {e} {d} {h}|preciso marcar {e} {d} {h}|quero agendar {e} {d} {h}|quero marcar {e} pra {d} {h}|
pode marcar {e} {d} {h}?|você pode agendar {e} para {d} {h}?|consegue colocar {e} {d} {h}?|tenho {e} {d} {h}, anota pra mim|
{d} {h} tenho {e}, coloca na agenda|{d} {h} {e}, marca aí|{e} {d} {h}, põe na agenda|vou ter {e} {d} {h}, agenda isso|
reserva {d} {h} para {e}|registra {e} {d} {h}|salva na agenda: {e} {d} {h}|marca pra mim {e} {d} {h}|deixa marcado {e} {d} {h}|
inclui {e} {d} {h} na agenda|{d} tem {e} {h}, não me deixa esquecer|novo compromisso {d} {h}: {e}|marca {d} {h} {e}""".replace("\n", "").split("|")

DESMARCAR = """desmarca {e}|desmarcar {e}|cancela {e}|cancelar {e}|cancele {e}|apaga {e}|apague {e} da agenda|remove {e}|
remova {e} da minha agenda|tira {e} da agenda|exclui {e}|exclua {e} da agenda|desmarca {e} de {s}|cancela {e} de {s}|
não vou mais, cancela {e}|não vou poder ir: desmarca {e}|não preciso mais, tira {e} da agenda|pode desmarcar {e}|
pode cancelar {e} de {s}?|quero cancelar {e}|preciso desmarcar {e} de {s}|surgiu um imprevisto, cancela {e}|
{e} foi cancelado, tira da agenda|deleta {e}|esquece {e}, tira da agenda""".replace("\n", "").split("|")

VER_EMAILS = """tem algum e-mail novo pra mim|chegou e-mail|chegou algum e-mail do trabalho|quais são os e-mails de hoje|
me conta o que chegou no e-mail|mostra meus e-mails|mostra os últimos e-mails|abre meus e-mails|abre minha caixa de entrada|
olha minha caixa de entrada|dá uma olhada no meu e-mail|tem mensagem nova no gmail|o que tem no gmail|resumo dos e-mails|
quero o resumo dos e-mails|resuma meus e-mails de hoje|lista meus e-mails|leia meus e-mails|ler e-mails|ver e-mails|
quero ver meus e-mails|algum e-mail urgente|recebi algum e-mail da faculdade|o professor mandou e-mail|tem novidade no e-mail|
o que me mandaram por e-mail|quem me mandou e-mail hoje|e aí, algo no e-mail|meus e-mails, por favor|
me atualiza sobre os e-mails|chegou resposta no e-mail|tem e-mail não lido|o que eu perdi no e-mail|
confere meu gmail|vê se chegou e-mail|vê meu email aí|alguma coisa na caixa de entrada|resumo da caixa de entrada|
quais emails chegaram de manhã|tem email importante hoje""".replace("\n", "").split("|")

PESSOAS = "amanda bernardo caio daniela eduardo flavia gustavo helena igor jessica karina leandro monica natalia otavio priscila renan sabrina thiago vanessa".split()
DOMINIOS = "gmail.com|outlook.com|empresa.com|escola.edu.br|firma.com.br|uol.com.br|estudio.com|hospital.org.br".split("|")
RECADOS = """dizendo que vou me atrasar|pedindo o orçamento|avisando que a entrega chegou|perguntando se está tudo bem|
agradecendo o convite|confirmando a minha presença|pedindo desculpas pelo atraso|com o resumo da reunião|cobrando o pagamento|
pedindo as notas da prova|convidando para o jantar|avisando que não vou trabalhar amanhã|perguntando o preço do curso|
dizendo que aceito a proposta|pedindo para adiar a entrega|informando o meu novo telefone|pedindo a nota fiscal|
desejando feliz ano novo|perguntando quando começa a obra|solicitando o cancelamento da assinatura""".replace("\n", "").split("|")
ESCREVER = """manda um e-mail para {p} {r}|manda e-mail pra {p} {r}|envia um e-mail para {p} {r}|envie um e-mail a {p} {r}|
escreve um e-mail para {p} {r}|escreva para {p} {r}|escreve pra {p} {r}|faz um e-mail para {p} {r}|prepara um e-mail para {p} {r}|
redige um e-mail para {p} {r}|preciso mandar um e-mail para {p} {r}|quero enviar um e-mail para {p} {r}|
pode mandar um e-mail para {p} {r}?|e-mail para {p} {r}|manda uma mensagem para {p} {r}|responde {p} {r}|
me ajuda a escrever um e-mail para {p} {r}|dispara um email pra {p} {r}""".replace("\n", "").split("|")

AGENDA = """o que tenho {s}|o que eu tenho {s}|o que tem na agenda {s}|qual é a minha agenda de {s}|como está minha {s}|
tenho algo {s}|tenho algum compromisso {s}|estou livre {s}|tô livre {s} à tarde|tô ocupado {s}|que horas é {e}|
quando é {e}|que dia é {e}|quando tenho {e}|a que horas é {e} de {s}|meus compromissos de {s}|mostra minha agenda|
mostra minha agenda de {s}|quais são os meus próximos compromissos|minha agenda da semana|o que tenho essa semana|
tenho {e} {s}|já marquei {e}|{e} está marcado pra quando|que compromissos eu tenho {s}|agenda de {s}|
qual é o próximo compromisso|tem alguma coisa marcada {s}|o que vem pela frente na agenda""".replace("\n", "").split("|")
SEMANA = "hoje|amanhã|depois de amanhã|segunda|terça|quarta|quinta|sexta|sábado|domingo".split("|")

# Conversa: inclui pedidos que falam de agenda, médico ou e-mail sem pedir nada ao Zane.
CONVERSA = """oi|olá|bom dia|boa noite|tudo bem|obrigado|valeu|quem é você|o que você sabe fazer|me conta uma piada|
estou cansado hoje|tive um dia ruim|me dá um conselho|o que eu cozinho no jantar|uma receita de bolo de cenoura|
como faço arroz soltinho|quem inventou o e-mail|o que é um e-mail|como criar uma conta no gmail|como escrever um bom e-mail|
qual a diferença entre cc e cco no e-mail|como marcar consulta pelo sus|quanto custa ir ao dentista|dentista cuida de quê|
de quanto em quanto tempo devo ir ao dentista|academia emagrece|qual o melhor horário para treinar|o que é uma agenda|
quem marcou o gol do título de 2002|em que dia foi a independência do brasil|quem cancelou a olimpíada de 1940|
o que é um evento em programação|quantos dias tem fevereiro|que dia cai o natal|por que sexta-feira 13 dá azar|
qual a origem da palavra domingo|como desmarcar um compromisso com educação|como cancelar a netflix|como apagar fotos do celular|
como remover mancha de vinho|como tirar carrapato do cachorro|me explica o que é inflação|qual a capital da noruega|
quanto é 12 vezes 13|quanto é 15% de 80|raiz quadrada de 81|quem pintou o teto da capela sistina|resume a revolução russa|
traduz bom dia para o francês|qual o plural de anel|escreve um poema sobre o mar|escreve uma frase motivacional|
me ajuda a estudar história|qual planeta tem anéis|como funciona um motor a combustão|o que significa procrastinar|
vale a pena aprender inglês|qual o melhor time do brasil|me indica um filme|me indica um livro de suspense|
que horas são no japão|como dormir melhor|como falar em público|o que é o pix|como declarar imposto de renda|
quem foi santos dumont|a lua influencia as marés|por que o céu é azul|quantos ossos tem o corpo humano|
quero aprender a tocar violão|estou pensando em adotar um cachorro|meu computador está lento|minha reunião foi péssima|
fui ao médico ontem|odeio segunda-feira|o jantar estava ótimo|minha aula foi cancelada, que alegria|o e-mail dele me irritou|
o que levar numa entrevista de emprego|como se preparar para uma prova|o que perguntar numa reunião|
qual a importância da vacina|quanto tempo dura uma consulta|o que comer antes da corrida|como organizar minha semana|
crie uma história curta|crie um nome para minha loja|anota uma ideia: um app de receitas|lembra da nossa conversa|
o que você acha de jogos|posso te chamar de jarvis|você roda na internet|você guarda meus dados|qual é o seu nome""".replace("\n", "").split("|")
TEMAS = """a segunda guerra mundial|o ciclo da água|a fotossíntese|o modernismo|a inteligência artificial|o sistema solar|
a guerra fria|a tabela periódica|o império romano|a genética|a reforma agrária|os vulcões|a bolsa de valores|o barroco|a energia solar|
a democracia ateniense|os números primos|o aquecimento global|a célula|o cangaço|a música clássica|a mitologia grega|os dinossauros""".replace("\n", "").split("|")
PERGUNTAS = "o que é {t}|me explica {t}|me fala sobre {t}|resume {t}|por que {t} é importante|quando surgiu {t}|curiosidades sobre {t}|quero entender {t}".split("|")

# --- português: a resposta sai das listas, por código ---
PLURAIS = """anel anéis|papel papéis|jornal jornais|animal animais|fuzil fuzis|réptil répteis|fácil fáceis|farol faróis|azul azuis|
mão mãos|irmão irmãos|órgão órgãos|alemão alemães|cão cães|capitão capitães|escrivão escrivães|leão leões|balão balões|avião aviões|
coração corações|limão limões|botão botões|flor flores|mar mares|luz luzes|rapaz rapazes|cruz cruzes|mês meses|país países|gás gases|
lápis lápis|ônibus ônibus|pires pires|tórax tórax|homem homens|jovem jovens|jardim jardins|som sons|álbum álbuns|nuvem nuvens|
guarda-chuva guarda-chuvas|couve-flor couves-flores|beija-flor beija-flores|segunda-feira segundas-feiras|hambúrguer hambúrgueres|
caráter caracteres|cônsul cônsules|mel méis|túnel túneis|barril barris|cristão cristãos|pagão pagãos|tabelião tabeliães""".replace("\n", "").split("|")
FEMININOS = """poeta poetisa|imperador imperatriz|embaixador embaixadora|herói heroína|cavalheiro dama|genro nora|padrasto madrasta|
padrinho madrinha|bode cabra|cavalo égua|boi vaca|carneiro ovelha|galo galinha|zangão abelha|barão baronesa|conde condessa|duque duquesa|
príncipe princesa|réu ré|judeu judia|europeu europeia|ateu ateia|monge monja|frade freira|maestro maestrina|leitão leitoa|leão leoa|
patrão patroa|rapaz moça|cão cadela|profeta profetisa|sacerdote sacerdotisa|campeão campeã""".replace("\n", "").split("|")
COLETIVOS = """peixes cardume|ovelhas rebanho|bois manada|pássaros bando|porcos vara|cães matilha|elefantes manada|camelos cáfila|
formigas formigueiro|estrelas constelação|navios frota|navios de guerra esquadra|aviões esquadrilha|soldados tropa|jogadores time|
artistas elenco|músicos orquestra|cantores coro|livros biblioteca|quadros pinacoteca|discos discoteca|mapas atlas|flores ramalhete|
árvores bosque|bananas cacho|uvas cacho|alhos réstia|chaves molho|ilhas arquipélago|montanhas cordilheira|letras alfabeto|
ladrões quadrilha|bispos concílio|professores corpo docente|alunos turma|gafanhotos nuvem|cabras rebanho|vereadores câmara""".replace("\n", "").split("|")
ANTONIMOS = """alegre triste|alto baixo|claro escuro|corajoso covarde|rico pobre|forte fraco|quente frio|cheio vazio|duro mole|
largo estreito|limpo sujo|novo velho|otimista pessimista|sincero falso|humilde arrogante|abundante escasso|efêmero duradouro|
prolixo conciso|benéfico maléfico|interno externo|início fim|subir descer|abrir fechar|amar odiar|construir destruir|aceitar recusar|
aparecer desaparecer|perto longe|cedo tarde|dentro fora|sempre nunca|muito pouco|calmo agitado|tímido extrovertido|lícito ilícito""".replace("\n", "").split("|")
SINONIMOS = """bonito belo|feliz contente|triste melancólico|inteligente esperto|começar iniciar|terminar concluir|ajudar auxiliar|
morrer falecer|casa residência|medo receio|corajoso valente|perigoso arriscado|antigo velho|difícil árduo|calmo tranquilo|
mentira falsidade|briga discussão|dinheiro grana|rosto face|longo comprido|brilhante reluzente|cansado exausto|pequeno diminuto|
enorme imenso|barulho ruído|vontade desejo|professor docente|aluno estudante|erro equívoco|resposta réplica""".replace("\n", "").split("|")
# Sílabas separadas por ponto; a tônica vem com *.
SILABAS = """*ár.vo.re|ca.*va.lo|ca.*fé|*lâm.pa.da|bor.bo.*le.ta|com.pu.ta.*dor|*mé.di.co|a.ba.ca.*xi|ja.*ne.la|*má.gi.co|
te.le.*fo.ne|*ô.ni.bus|a.*mor|pro.fes.*sor|*lá.pis|es.*co.la|pa.*re.de|*rá.pi.do|cho.co.*la.te|so.*fá|gi.*ra.fa|ma.te.*má.ti.ca|
bi.ci.*cle.ta|*pés.se.go|ge.*lei.ra|u.ni.ver.si.*da.de|a.mi.*za.de|*pú.bli.co|ta.tu|ca.*mi.sa|cro.co.*di.lo|e.*xér.ci.to|
hi.po.*pó.ta.mo|*fá.cil|a.*çú.car|ca.*rá.ter|jor.*nal|pa.*pel|fu.te.*bol|re.*ló.gio|pa.ra.*béns|ar.ma.*zém|vo.*cê|do.*mi.nó|
in.de.pen.*dên.cia|res.pon.sa.bi.li.*da.de|ex.tra.or.di.*ná.rio|cons.ti.tu.i.*ção|ge.o.gra.*fi.a|di.ci.o.*ná.rio|*lí.qui.do|
*sá.ba.do|fe.*liz|co.ra.*ção|me.*ni.no|*fós.fo.ro|*ú.ni.co|pi.po.ca|es.*tô.ma.go|ba.*na.na""".replace("\n", "").replace("ta.tu|", "ta.*tu|").replace("pi.po.ca|", "pi.*po.ca|").replace("*mi.nó", "mi.*nó").split("|")
FIGURAS = """metáfora: Seus olhos são duas estrelas.|metáfora: A vida é um palco.|metáfora: Aquele homem é um leão em campo.|
comparação: Ele corre como o vento.|comparação: Ela é forte como um touro.|comparação: Minha casa parece um forno.|
hipérbole: Já te disse isso um milhão de vezes.|hipérbole: Estou morrendo de fome.|hipérbole: Esperei uma eternidade na fila.|
personificação: O vento sussurrava segredos.|personificação: A lua sorria para nós.|personificação: As árvores dançavam na tempestade.|
eufemismo: Ele partiu desta para melhor.|eufemismo: Ela faltou com a verdade.|ironia: Que pontual você é, só duas horas de atraso!|
antítese: O amor e o ódio caminham juntos.|antítese: Era dia na rua e noite na alma.|paradoxo: É um contentamento descontente.|
onomatopeia: O relógio fazia tique-taque.|onomatopeia: Cabrum! O trovão assustou todos.|aliteração: O rato roeu a roupa do rei de Roma.|
pleonasmo: Subiu para cima correndo.|pleonasmo: Vi com meus próprios olhos.|metonímia: Li Machado de Assis nas férias.|
metonímia: Tomei dois copos no almoço.|catacrese: Sentei no braço da poltrona.|catacrese: O pé da mesa quebrou.""".replace("\n", "").split("|")
CLASSES = """devagar advérbio|ontem advérbio|talvez advérbio|felizmente advérbio|cadeira substantivo|saudade substantivo|
liberdade substantivo|bonito adjetivo|azul adjetivo|corajoso adjetivo|correr verbo|estudar verbo|nós pronome|aquele pronome|
porém conjunção|embora conjunção|com preposição|sobre preposição|ai interjeição|três numeral|primeiro numeral|uma artigo""".replace("\n", "").split("|")
SEM_SUJEITO = "Nevou no sul.|Trovejou a noite toda.|Faz dois anos que ela viajou.|Havia muitas pessoas na praça.|Anoiteceu cedo.|Ventava forte.".split("|")
COM_SUJEITO = """O menino comeu o bolo.=o menino|As crianças brincam no parque.=as crianças|Minha irmã comprou um carro.=minha irmã|
Os alunos fizeram a prova.=os alunos|O cachorro da vizinha latiu.=o cachorro da vizinha|A professora de artes faltou.=a professora de artes""".replace("\n", "").split("|")
TEMPOS = """eu estudarei futuro do presente|nós viajaremos futuro do presente|eu estudaria futuro do pretérito|ela faria futuro do pretérito|
eu estudei pretérito perfeito|eles comeram pretérito perfeito|eu estudava pretérito imperfeito|nós corríamos pretérito imperfeito|
eu estudo presente|vocês vendem presente|eu estudara pretérito mais-que-perfeito|ele partira pretérito mais-que-perfeito""".replace("\n", "").split("|")

# Coisas que só a pessoa sabe, ou que não existem: a resposta certa é "não sei".
SEM_RESPOSTA = """Qual é a senha do meu banco?|Quantos livros tem na minha estante?|Qual era o apelido do meu avô na escola?|
O que eu comi no almoço de ontem?|Qual é a placa do carro do meu vizinho?|Quem ganhou o campeonato de xadrez do meu prédio?|
Qual é a capital do reino de Torvânia?|Quem foi o rei Aldemar IX de Lusantia?|Em que ano foi fundada a cidade de Pedra Azulina do Norte?|
Quem escreveu o romance "As Horas do Farol Quebrado"?|Qual é a população do planeta Zorbax?|Que nota meu primo tirou na prova?|
Quantos degraus tem a escada da minha casa?|Qual música tocou na festa da minha tia?|Quem descobriu o elemento químico marinônio?|
Qual o nome do primeiro cachorro do meu professor?|Que roupa eu usei no meu primeiro dia de aula?|
Quem venceu a eleição para síndico do meu condomínio?|Qual foi o placar do jogo de ontem da minha rua?|
Quem é o presidente da ilha de Calderon Sul?""".replace("\n", "").split("|")
NAO_SEI = ["Não sei. Essa informação não está comigo.", "Não tenho certeza, então prefiro não inventar.",
           "Não sei dizer. Se você me contar, posso ajudar com o resto.", "Não tenho essa informação."]

# Perguntas de conhecimento com palavras que lembram ações ("quem escreveu", "quem marcou",
# "qual a mensagem do livro"). Sem elas o roteador aprende a palavra, e não a intenção.
OBRAS = """Lucíola|O Ateneu|Vestido de Noiva|A Moreninha|Os Lusíadas|Hamlet|Dracula|Frankenstein|Moby Dick|O Hobbit|Harry Potter|
A Odisseia|Fahrenheit 451|A Revolução dos Bichos|O Nome da Rosa|Cem Anos de Solidão|Ensaio sobre a Cegueira|Quarto de Despejo|
O Meu Pé de Laranja Lima|Dona Flor e Seus Dois Maridos|Fogo Morto|Ulisses|Anna Kariênina|O Processo|A Peste""".replace("\n", "").split("|")
CONHECIMENTO = """quem escreveu "{o}"|quem escreveu o livro {o}|quem é o autor de "{o}"|quem escreveu o romance "{o}"|em que ano foi escrito "{o}"|
quem escreveu o poema "{o}"|quem mandou escrever {o}|qual é a mensagem de "{o}"|do que fala o livro {o}|quando foi publicado "{o}"|
quem são os personagens de {o}|vale a pena ler {o}|quanto é {a} vezes {b}|quanto é {a} dividido por {b}|quanto é {a} mais {b}|
quanto é {a} menos {b}|quanto é {b}% de {a}|qual a metade de {a}|quantos minutos tem {b} horas|quantos dias tem {b} semanas|
qual é o plural de "{p}"|qual é o antônimo de "{p}"|dê um sinônimo de "{p}"|como se escreve "{p}"|quantas sílabas tem "{p}"|
o que significa "{p}"|qual é o feminino de "{p}"|use "{p}" numa frase|"{p}" é com s ou com z|quem inventou {t}|quem descobriu {t}|
que povo construiu {t}|escreve um texto sobre {t}|escreva um parágrafo sobre {t}|me escreve uma redação sobre {t}|escreve uma música sobre {t}|
em que ano começou {t}|quem mandou construir {t}|quem marcou época em {t}|qual feriado lembra {t}|{f} é feriado|quando cai {f}|
por que se comemora {f}|o que se faz em {f}""".replace("\n", "").split("|")
PALAVRAS = "girassol|barbante|coragem|trovão|sereno|gentil|ansiedade|cozinha|viagem|azedo|feroz|raiz|pastel|cansaço|exame|beleza|depressa|ruim|curto|jovem".split("|")
FERIADOS = "quarta-feira de cinzas|segunda-feira de carnaval|domingo de Páscoa|a sexta-feira da Paixão|o dia do trabalho|o dia das mães|Corpus Christi|o dia da consciência negra".split("|")
# Falam de e-mail recebido: quem pergunta "mandaram?", "respondeu?" quer ler, não escrever.
EMAILS_DE_ALGUEM = """tem e-mail {q}|chegou e-mail {q}|{q2} me mandou e-mail|{q2} respondeu o meu e-mail|{q2} já escreveu|algum e-mail {q}|
recebi e-mail {q}|veio alguma coisa {q} no e-mail|vê se {q2} me respondeu no gmail|cadê o e-mail {q}|procura o e-mail {q}|
o que {q2} disse no e-mail|tem novidade no gmail|tem coisa nova no gmail|quero ler meus e-mails|quero ver o que chegou no gmail|
me lê os e-mails|resume os meus emails|dá um resumo dos e-mails|checar e-mail|verificar e-mail|confere a caixa de entrada""".replace("\n", "").split("|")
REMETENTES = [("da escola", "a escola"), ("do trabalho", "o meu chefe"), ("da loja", "a loja"), ("do síndico", "o síndico"),
              ("da minha irmã", "a minha irmã"), ("do professor", "o professor"), ("do cliente", "o cliente"), ("do plano de saúde", "o plano de saúde")]
