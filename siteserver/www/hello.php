<?php
$sent = $_GET['name'] ?? '';
$name = is_string($sent) && preg_match('/^.{1,40}/us', trim($sent), $found) ? $found[0] : '';
$like_a_command = preg_match('/[;|&`$<>]/', $name) === 1;

$now = new DateTimeImmutable();
$minute = (int) $now->format('i') + (int) $now->format('s') / 60;

function at(float $turn, float $radius): string
{
    return sprintf('%.2f %.2f', sin($turn * 2 * M_PI) * $radius, -cos($turn * 2 * M_PI) * $radius);
}

function text(string $text): string
{
    return htmlspecialchars($text, ENT_QUOTES);
}

$turn = max($minute / 60, 0.0001);
$wedge = sprintf('M0 0V-100A100 100 0 %d 1 %sZ', $turn > 0.5 ? 1 : 0, at($turn, 100));
?>
<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= $now->format('H:i') ?> 有人敲門</title>
<link rel="icon" href="/icon.svg">
<link rel="stylesheet" href="/style.css">
</head>
<body style="--h: <?= $like_a_command ? 160 : 72 ?>">
<header><a class="name" href="https://github.com/evilryo0309">Ian Ho</a><a href="/">回到門口</a></header>
<main>
  <div>
    <p class="what">PHP 在 <?= $now->format('H:i:s') ?> 寫好這一頁</p>
    <h1><?= $name === '' ? '你好。' : text($name) . '，你好。' ?></h1>
<?php if ($like_a_command): ?>
    <p class="say">你的名字看起來像一條指令。它在這裡只是幾個字，伺服器沒有把它交給 shell，所以什麼都沒有發生。</p>
<?php else: ?>
    <p class="say">這個鐘沒有用到 JavaScript。你敲門的那一刻，PHP 算好指針的角度，畫完才送出來。重新整理，它就再畫一次。</p>
<?php endif ?>
    <p class="english" lang="en">PHP worked out the angle of the hand when you knocked, and drew this clock before sending it.</p>
    <form action="/hello.php">
      <label for="name">你的名字</label>
      <input id="name" name="name" maxlength="40" placeholder="寫上名字再敲一次" value="<?= text($name) ?>" autocomplete="off">
      <button>敲門</button>
    </form>
  </div>
  <svg class="dial" viewBox="-124 -124 248 248" role="img" aria-label="時鐘：<?= $now->format('H:i') ?>">
    <defs><clipPath id="passed"><path d="<?= $wedge ?>"/></clipPath></defs>
    <circle class="face" r="100"/>
    <text class="number clock" y="22" font-size="62"><?= $now->format('H:i') ?></text>
    <g clip-path="url(#passed)"><circle class="wedge" r="100"/><text class="number over clock" y="22" font-size="62"><?= $now->format('H:i') ?></text></g>
    <circle class="ring" r="106"/>
<?php for ($hour = 0; $hour < 12; $hour++): ?>
    <path class="ring" d="M<?= at($hour / 12, 106) ?>L<?= at($hour / 12, 110) ?>"/>
    <text class="step" transform="translate(<?= at($hour / 12, 117) ?>)"><?= $hour * 5 ?></text>
<?php endfor ?>
    <path class="hand" d="M0 0L<?= at($turn, 112) ?>"/>
  </svg>
</main>
<footer>你送來的是 <code><?= text($_SERVER['REQUEST_URI']) ?></code></footer>
</body>
</html>
