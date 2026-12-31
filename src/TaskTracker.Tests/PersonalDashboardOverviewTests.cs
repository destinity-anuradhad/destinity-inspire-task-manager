using TaskTracker.Data;
using TaskTracker.Models;
using TaskTracker.Services;
using TaskTracker.Tests.Helpers;
using Xunit;

namespace TaskTracker.Tests;

public class PersonalDashboardOverviewTests
{
    private static TaskItem AddTask(AppDbContext db, int? userId = 1, int teamId = 1,
        string status = "To Do", string type = "Task", DateTime? due = null,
        decimal? estimate = null, decimal? actual = null, string? property = null,
        string priority = "Medium", bool deleted = false)
    {
        var task = new TaskItem
        {
            Goal = "Personal overview task", TeamId = teamId, Owner = "Alice", Status = status,
            ItemType = type, EndDate = due, Weight = estimate, ActualHours = actual,
            Property = property, Priority = priority, IsDeleted = deleted, RowVersion = [],
        };
        db.Tasks.Add(task);
        db.SaveChanges();
        if (userId.HasValue)
        {
            db.TaskOwners.Add(new TaskOwner { TaskId = task.Id, UserId = userId.Value });
            db.SaveChanges();
        }
        return task;
    }

    private static void AddUsers(AppDbContext db)
    {
        db.AppUsers.AddRange(
            new AppUser { Id = 1, DisplayName = "Alice", Username = "alice" },
            new AppUser { Id = 2, DisplayName = "Bob", Username = "bob" });
        db.SaveChanges();
    }

    [Fact]
    public async Task Overview_AggregatesOnlyOwnedActiveTeamWork_UsingDueDatesAndCompletionRules()
    {
        using var db = DbContextFactory.Create(nameof(Overview_AggregatesOnlyOwnedActiveTeamWork_UsingDueDatesAndCompletionRules));
        AddUsers(db);
        var overdue = AddTask(db, due: DateTime.Today.AddDays(-8), estimate: 5, actual: 2, property: "Client A");
        var blocked = AddTask(db, status: "Blocked", due: DateTime.Today, estimate: 8, actual: 1, property: "Client A");
        AddTask(db, status: "Done", due: DateTime.Today, estimate: 4, actual: 4, property: "Client A");
        AddTask(db, status: "Resolved", type: "Bug", due: DateTime.Today, estimate: 3, actual: 1, property: "Client B");
        var active = AddTask(db, status: "In Progress", estimate: 2);
        AddTask(db, userId: 2, due: DateTime.Today, estimate: 100);
        AddTask(db, teamId: 2, due: DateTime.Today, estimate: 100);
        AddTask(db, deleted: true, due: DateTime.Today, estimate: 100);
        AddTask(db, userId: null, due: DateTime.Today, estimate: 100);

        var data = await new DashboardService(db).GetPersonalAsync("Alice", 1);

        Assert.Equal(5, data.Total);
        Assert.Equal(2, data.Done);
        Assert.Equal(3, data.Outstanding);
        Assert.Equal(1, data.Blocked);
        Assert.Equal(1, data.Overdue);
        Assert.Equal(1, data.DueToday);
        Assert.Equal(1, data.WithoutDueDate);
        Assert.Equal(22m, data.EstimatedHours);
        Assert.Equal(8m, data.LoggedHours);
        Assert.Equal(15m, data.OpenEstimateHours);
        Assert.Equal(5, data.ByStatus.Values.Sum());
        Assert.Equal(7, data.Week.Count);
        Assert.Equal(DayOfWeek.Monday, data.Week[0].Date.DayOfWeek);
        Assert.Equal(1, data.Week.Sum(day => day.Due));
        Assert.Equal(1, data.Week.Single(day => day.Date == DateTime.Today).Due);
        Assert.Equal(new[] { overdue.Id, blocked.Id, active.Id }, data.FocusTasks.Select(task => task.Id));
        Assert.Equal(2, data.Properties.Count);
        Assert.Equal("Client A", data.Properties[0].Name);
        Assert.Equal(3, data.Properties[0].Total);
        Assert.Equal(1, data.Properties[0].Done);
        Assert.Equal(33, data.Properties[0].CompletionPct);
    }

    [Fact]
    public async Task Overview_FocusIsLimitedAndPrioritised_WhileTotalsIncludeAllOwnedWork()
    {
        using var db = DbContextFactory.Create(nameof(Overview_FocusIsLimitedAndPrioritised_WhileTotalsIncludeAllOwnedWork));
        AddUsers(db);
        for (var index = 0; index < 19; index++)
            AddTask(db, due: DateTime.Today.AddDays(1), estimate: 2, property: "Client " + index,
                priority: index == 18 ? "Critical" : "Low");
        AddTask(db, priority: "Critical", estimate: 3);

        var data = await new DashboardService(db).GetPersonalAsync("Alice", 1);

        Assert.Equal(20, data.Outstanding);
        Assert.Equal(41m, data.OpenEstimateHours);
        Assert.Equal(12, data.FocusTasks.Count);
        Assert.Equal("Critical", data.FocusTasks[0].Priority);
        Assert.All(data.FocusTasks, task => Assert.True(task.EndDate.HasValue));
        Assert.Equal(4, data.Properties.Count);
        Assert.Equal(20, data.ByStatus.Values.Sum());
    }

    [Fact]
    public async Task Overview_UnknownOwnerHasEmptyInsightsAndACompleteWeek()
    {
        using var db = DbContextFactory.Create(nameof(Overview_UnknownOwnerHasEmptyInsightsAndACompleteWeek));
        AddUsers(db);
        AddTask(db, estimate: 100, due: DateTime.Today);

        var data = await new DashboardService(db).GetPersonalAsync("Unknown", 1);

        Assert.Equal(0, data.Outstanding);
        Assert.Equal(0, data.EstimatedHours);
        Assert.Empty(data.FocusTasks);
        Assert.Empty(data.Properties);
        Assert.Empty(data.ByStatus);
        Assert.Equal(7, data.Week.Count);
        Assert.All(data.Week, day => Assert.Equal(0, day.Due));
    }
}
